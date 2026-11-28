use flate2::read::GzDecoder;
use std::fs;
use std::io::{self, Read};
use std::path::{Component, Path, PathBuf};

pub const BUNDLE_MAGIC: &[u8; 4] = b"DBH1";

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

/// Validates and converts a POSIX-style relative bundle entry path into a safe `PathBuf`.
pub fn safe_rel_path(raw: &str) -> Result<PathBuf, String> {
    if raw.is_empty() || raw.contains('\0') || raw.contains(':') {
        return Err(format!("invalid bundle entry path: {raw:?}"));
    }
    let normalized = raw.replace('\\', "/");
    if normalized.starts_with('/') {
        return Err(format!("absolute bundle entry path forbidden: {raw:?}"));
    }
    let mut out = PathBuf::new();
    for part in Path::new(&normalized).components() {
        match part {
            Component::Normal(seg) => out.push(seg),
            Component::CurDir => {}
            _ => return Err(format!("unsafe bundle entry path component: {raw:?}")),
        }
    }
    if out.as_os_str().is_empty() {
        return Err(format!("empty bundle entry path: {raw:?}"));
    }
    Ok(out)
}

/// Extracts a solid gzip-compressed `DBH1` bundle into `target_dir`.
pub fn extract_bundle<F>(
    compressed: &[u8],
    target_dir: &Path,
    mut on_file: F,
) -> Result<usize, String>
where
    F: FnMut(usize, usize, &str),
{
    if compressed.is_empty() {
        return Err(
            "Installer payload is empty (build with `python dopamine.py installer`).".to_string(),
        );
    }

    fs::create_dir_all(target_dir)
        .map_err(|e| format!("failed to create {}: {e}", target_dir.display()))?;

    let mut dec = GzDecoder::new(compressed);
    let mut magic = [0u8; 4];
    dec.read_exact(&mut magic)
        .map_err(|e| format!("corrupt bundle header: {e}"))?;
    if &magic != BUNDLE_MAGIC {
        return Err(format!("unexpected bundle magic: {magic:?}"));
    }

    let total = read_u32_le(&mut dec).map_err(|e| format!("corrupt file count: {e}"))? as usize;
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
        let rel_str = String::from_utf8(path_bytes)
            .map_err(|e| format!("non-UTF-8 path at #{idx}: {e}"))?;
        let rel = safe_rel_path(&rel_str)?;

        let file_len =
            read_u64_le(&mut dec).map_err(|e| format!("corrupt file len for {rel_str}: {e}"))?;
        let dst = target_dir.join(&rel);
        if let Some(parent) = dst.parent() {
            fs::create_dir_all(parent)
                .map_err(|e| format!("failed to create {}: {e}", parent.display()))?;
        }

        let mut out = fs::File::create(&dst)
            .map_err(|e| format!("failed to write {}: {e}", dst.display()))?;
        let mut remaining = file_len;
        while remaining > 0 {
            let chunk = remaining.min(copy_buf.len() as u64) as usize;
            dec.read_exact(&mut copy_buf[..chunk])
                .map_err(|e| format!("unexpected EOF reading {rel_str}: {e}"))?;
            io::Write::write_all(&mut out, &copy_buf[..chunk])
                .map_err(|e| format!("disk write error for {}: {e}", dst.display()))?;
            remaining -= chunk as u64;
        }

        on_file(idx + 1, total, &rel_str);
    }

    Ok(total)
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::write::GzEncoder;
    use flate2::Compression;
    use std::io::Write;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn pack_test_bundle(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut enc = GzEncoder::new(Vec::new(), Compression::default());
        enc.write_all(BUNDLE_MAGIC).unwrap();
        enc.write_all(&(entries.len() as u32).to_le_bytes()).unwrap();
        for (path, data) in entries {
            let pb = path.as_bytes();
            enc.write_all(&(pb.len() as u32).to_le_bytes()).unwrap();
            enc.write_all(pb).unwrap();
            enc.write_all(&(data.len() as u64).to_le_bytes()).unwrap();
            enc.write_all(data).unwrap();
        }
        enc.finish().unwrap()
    }

    #[test]
    fn roundtrip_extracts_nested_files() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let tmp = std::env::temp_dir().join(format!("dopamine-bundle-test-{stamp}"));
        let blob = pack_test_bundle(&[
            ("dopamine.py", b"print('ok')\n"),
            ("pipeline/platforms/windows.py", b"# win\n"),
        ]);
        let mut seen = Vec::new();
        let count = extract_bundle(&blob, &tmp, |i, n, p| {
            seen.push((i, n, p.to_string()));
        })
        .expect("extract");
        assert_eq!(count, 2);
        assert_eq!(seen.len(), 2);
        assert_eq!(fs::read(tmp.join("dopamine.py")).unwrap(), b"print('ok')\n");
        assert_eq!(
            fs::read(tmp.join("pipeline/platforms/windows.py")).unwrap(),
            b"# win\n"
        );
        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn rejects_path_traversal_entries() {
        assert!(safe_rel_path("../escape.txt").is_err());
        assert!(safe_rel_path("/etc/passwd").is_err());
        assert!(safe_rel_path("C:/Windows/System32/bad.dll").is_err());
        assert!(safe_rel_path("").is_err());
        assert_eq!(
            safe_rel_path("pipeline/build_client.py").unwrap(),
            PathBuf::from("pipeline/build_client.py")
        );
    }
}
