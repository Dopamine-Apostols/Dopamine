use crate::updater::set_executable_0755;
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

/// Validates and converts a POSIX-style relative `DBH1` bundle entry path into a safe `PathBuf`.
/// Rejects empty paths, NUL bytes, colon/drive-letter prefixes, leading `/` or `\`, and `..` traversal.
pub fn safe_rel_path(raw: &str) -> Result<PathBuf, String> {
    if raw.is_empty() || raw.contains('\0') || raw.contains(':') {
        return Err(format!("invalid bundle entry path: {raw:?}"));
    }
    if raw.starts_with('/') || raw.starts_with('\\') {
        return Err(format!("absolute bundle entry path forbidden: {raw:?}"));
    }
    let normalized = raw.replace('\\', "/");
    if normalized.starts_with('/') {
        return Err(format!("absolute bundle entry path forbidden: {raw:?}"));
    }
    let p = Path::new(&normalized);
    if p.is_absolute() {
        return Err(format!("absolute bundle entry path forbidden: {raw:?}"));
    }
    let mut out = PathBuf::new();
    for part in p.components() {
        match part {
            Component::Normal(seg) => out.push(seg),
            Component::CurDir => {}
            Component::ParentDir | Component::RootDir | Component::Prefix(_) => {
                return Err(format!("unsafe bundle entry path component: {raw:?}"));
            }
        }
    }
    if out.as_os_str().is_empty() {
        return Err(format!("empty bundle entry path: {raw:?}"));
    }
    Ok(out)
}

/// Extracts a solid gzip-compressed `DBH1` archive using a caller-supplied destination mapper
/// and executable-bit predicate.
pub fn extract_with_mapper<M, E, F>(
    compressed: &[u8],
    mut map_dest: M,
    mut is_executable: E,
    mut on_file: F,
) -> Result<ExtractStats, String>
where
    M: FnMut(&str, &Path) -> PathBuf,
    E: FnMut(&str) -> bool,
    F: FnMut(usize, usize, &str),
{
    if compressed.is_empty() {
        return Err(
            "Installer payload is empty (build with `python3 dopamine.py installer`).".to_string(),
        );
    }

    let mut dec = GzDecoder::new(compressed);
    let mut magic = [0u8; 4];
    dec.read_exact(&mut magic)
        .map_err(|e| format!("corrupt bundle header: {e}"))?;
    if &magic != BUNDLE_MAGIC {
        return Err(format!("unexpected bundle magic: {magic:?}"));
    }

    let total = read_u32_le(&mut dec).map_err(|e| format!("corrupt file count: {e}"))? as usize;
    let mut total_bytes = 0u64;
    let mut copy_buf = vec![0u8; 64 * 1024];

    for idx in 0..total {
        let path_len =
            read_u32_le(&mut dec).map_err(|e| format!("corrupt path len at #{idx}: {e}"))? as usize;
        if path_len == 0 || path_len > 4096 {
            return Err(format!("invalid path len {path_len} at #{idx}"));
        }
        let mut path_bytes = vec![0u8; path_len];
        dec.read_exact(&mut path_bytes)
            .map_err(|e| format!("corrupt path bytes at #{idx}: {e}"))?;
        let rel_str =
            String::from_utf8(path_bytes).map_err(|e| format!("non-UTF-8 path at #{idx}: {e}"))?;
        let rel = safe_rel_path(&rel_str)?;

        let file_len =
            read_u64_le(&mut dec).map_err(|e| format!("corrupt file len for {rel_str}: {e}"))?;
        let dst = map_dest(&rel_str, &rel);
        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent)
                .map_err(|e| format!("failed to create {}: {e}", parent.display()))?;
        }

        let mut out =
            File::create(&dst).map_err(|e| format!("failed to write {}: {e}", dst.display()))?;
        let mut remaining = file_len;
        while remaining > 0 {
            let chunk = remaining.min(copy_buf.len() as u64) as usize;
            dec.read_exact(&mut copy_buf[..chunk])
                .map_err(|e| format!("unexpected EOF reading {rel_str}: {e}"))?;
            out.write_all(&copy_buf[..chunk])
                .map_err(|e| format!("disk write error for {}: {e}", dst.display()))?;
            remaining -= chunk as u64;
        }
        drop(out);

        if is_executable(&rel_str) {
            set_executable_0755(&dst)
                .map_err(|e| format!("failed to chmod 0755 {}: {e}", dst.display()))?;
        }

        total_bytes += file_len;
        on_file(idx + 1, total, &rel_str);
    }

    Ok(ExtractStats {
        files: total,
        bytes: total_bytes,
    })
}

/// Extracts a solid gzip-compressed `DBH1` archive directly into `target_dir`.
pub fn extract_bundle<E, F>(
    compressed: &[u8],
    target_dir: &Path,
    is_executable: E,
    on_file: F,
) -> Result<ExtractStats, String>
where
    E: FnMut(&str) -> bool,
    F: FnMut(usize, usize, &str),
{
    fs::create_dir_all(target_dir)
        .map_err(|e| format!("failed to create {}: {e}", target_dir.display()))?;
    extract_with_mapper(
        compressed,
        |_rel_str, rel| target_dir.join(rel),
        is_executable,
        on_file,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::write::GzEncoder;
    use flate2::Compression;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn pack_test_bundle(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut enc = GzEncoder::new(Vec::new(), Compression::default());
        enc.write_all(BUNDLE_MAGIC).unwrap();
        enc.write_all(&(entries.len() as u32).to_le_bytes())
            .unwrap();
        for (path, data) in entries {
            let pb = path.as_bytes();
            enc.write_all(&(pb.len() as u32).to_le_bytes()).unwrap();
            enc.write_all(pb).unwrap();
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
            "dopamine_core_bundle_{tag}_{}_{nanos}",
            std::process::id()
        ))
    }

    #[test]
    fn safe_rel_path_validates_and_rejects_unsafe_entries() {
        for bad in [
            "",
            ".",
            "./",
            "../escape.txt",
            "a/../../evil",
            "/etc/passwd",
            "\\windows\\system32\\evil.dll",
            "C:/Windows/System32/bad.dll",
            "D:\\evil.exe",
            "foo:bar",
            "foo\0bar",
        ] {
            assert!(
                safe_rel_path(bad).is_err(),
                "expected safe_rel_path to reject {bad:?}"
            );
        }

        assert_eq!(
            safe_rel_path("pipeline/build_client.py").unwrap(),
            PathBuf::from("pipeline/build_client.py")
        );
        assert_eq!(
            safe_rel_path("./nested\\sub/file.txt").unwrap(),
            PathBuf::from("nested/sub/file.txt")
        );
    }

    #[test]
    fn extract_bundle_roundtrip_stats_and_exec_bits() {
        let blob = pack_test_bundle(&[
            ("dopamine-studio-linux", b"\x7fELF_FAKE"),
            ("dopamine.py", b"#!/usr/bin/env python3\nprint('ok')\n"),
            ("pipeline/platforms/linux.py", b"x = 1\n"),
        ]);
        let dst = unique_temp_dir("roundtrip");
        let mut seen = Vec::new();
        let stats = extract_bundle(
            &blob,
            &dst,
            |rel| matches!(rel, "dopamine-studio-linux" | "dopamine.py"),
            |i, n, rel| seen.push((i, n, rel.to_string())),
        )
        .expect("extract");

        assert_eq!(stats.files, 3);
        assert_eq!(
            stats.bytes,
            (b"\x7fELF_FAKE".len()
                + b"#!/usr/bin/env python3\nprint('ok')\n".len()
                + b"x = 1\n".len()) as u64
        );
        assert_eq!(seen.len(), 3);
        assert_eq!(
            fs::read(dst.join("dopamine-studio-linux")).unwrap(),
            b"\x7fELF_FAKE"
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
    fn extract_with_mapper_rejects_empty_bad_magic_and_traversal() {
        let dst = unique_temp_dir("errors");
        assert!(extract_bundle(&[], &dst, |_| false, |_, _, _| {}).is_err());

        let mut bad_magic = GzEncoder::new(Vec::new(), Compression::default());
        bad_magic.write_all(b"NOPE\x00\x00\x00\x00").unwrap();
        let bad_blob = bad_magic.finish().unwrap();
        assert!(extract_bundle(&bad_blob, &dst, |_| false, |_, _, _| {}).is_err());

        for bad in ["../escape.sh", "/etc/passwd", "C:\\evil.dll", "\\unc\\path"] {
            let gz = pack_test_bundle(&[(bad, b"nope")]);
            assert!(
                extract_bundle(&gz, &dst, |_| false, |_, _, _| {}).is_err(),
                "expected extraction failure for {bad:?}"
            );
        }

        let _ = fs::remove_dir_all(&dst);
    }
}
