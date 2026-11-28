use flate2::read::GzDecoder;
use std::fs;
use std::io::{self, Read};
use std::path::{Component, Path, PathBuf};

pub const BUNDLE_MAGIC: &[u8; 4] = b"DBH1";
pub const STUDIO_BINARY_ENTRY: &str = "dopamine-studio-macos";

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

#[cfg(unix)]
pub fn set_executable(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;
    let mut perms = fs::metadata(path)
        .map_err(|e| format!("failed to stat {}: {e}", path.display()))?
        .permissions();
    perms.set_mode(0o755);
    fs::set_permissions(path, perms)
        .map_err(|e| format!("failed to chmod 0755 {}: {e}", path.display()))
}

#[cfg(not(unix))]
pub fn set_executable(_path: &Path) -> Result<(), String> {
    Ok(())
}

fn needs_executable_bit(rel_str: &str) -> bool {
    rel_str == STUDIO_BINARY_ENTRY
        || rel_str == "dopamine.py"
        || rel_str.ends_with(".sh")
        || rel_str.ends_with(".command")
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

fn extract_with_mapper<M, F>(
    compressed: &[u8],
    mut map_dest: M,
    mut on_file: F,
) -> Result<usize, String>
where
    M: FnMut(&str, &Path) -> PathBuf,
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
        let dst = map_dest(&rel_str, &rel);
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
        drop(out);

        if needs_executable_bit(&rel_str) {
            set_executable(&dst)?;
        }

        on_file(idx + 1, total, &rel_str);
    }

    Ok(total)
}

/// Extracts a solid gzip-compressed `DBH1` bundle into a macOS `.app` bundle layout:
/// `dopamine-studio-macos` -> `Contents/MacOS/dopamine-studio-macos`, all other files -> `Contents/Resources/`.
pub fn extract_app_bundle<F>(
    compressed: &[u8],
    app_bundle_dir: &Path,
    on_file: F,
) -> Result<usize, String>
where
    F: FnMut(usize, usize, &str),
{
    let macos_dir = app_bundle_dir.join("Contents").join("MacOS");
    let resources_dir = app_bundle_dir.join("Contents").join("Resources");
    fs::create_dir_all(&macos_dir)
        .map_err(|e| format!("failed to create {}: {e}", macos_dir.display()))?;
    fs::create_dir_all(&resources_dir)
        .map_err(|e| format!("failed to create {}: {e}", resources_dir.display()))?;

    extract_with_mapper(
        compressed,
        |rel_str, rel| {
            if rel_str == STUDIO_BINARY_ENTRY {
                macos_dir.join(STUDIO_BINARY_ENTRY)
            } else {
                resources_dir.join(rel)
            }
        },
        on_file,
    )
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
    fn roundtrip_extracts_into_app_bundle_with_exec_bits() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let tmp = std::env::temp_dir().join(format!("dopamine-macos-bundle-test-{stamp}.app"));
        let blob = pack_test_bundle(&[
            ("dopamine-studio-macos", b"\xcf\xfa\xed\xfeFAKE"),
            ("dopamine.py", b"#!/usr/bin/env python3\nprint('ok')\n"),
            ("pipeline/platforms/macos.py", b"# macos\n"),
        ]);
        let mut seen = Vec::new();
        let count = extract_app_bundle(&blob, &tmp, |i, n, p| {
            seen.push((i, n, p.to_string()));
        })
        .expect("extract");
        assert_eq!(count, 3);
        assert_eq!(seen.len(), 3);

        let bin = tmp.join("Contents/MacOS/dopamine-studio-macos");
        let py = tmp.join("Contents/Resources/dopamine.py");
        let plat = tmp.join("Contents/Resources/pipeline/platforms/macos.py");
        assert_eq!(fs::read(&bin).unwrap(), b"\xcf\xfa\xed\xfeFAKE");
        assert_eq!(fs::read(&py).unwrap(), b"#!/usr/bin/env python3\nprint('ok')\n");
        assert_eq!(fs::read(&plat).unwrap(), b"# macos\n");

        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(fs::metadata(&bin).unwrap().permissions().mode() & 0o111, 0o111);
            assert_eq!(fs::metadata(&py).unwrap().permissions().mode() & 0o111, 0o111);
        }

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn rejects_path_traversal_entries() {
        assert!(safe_rel_path("../escape.txt").is_err());
        assert!(safe_rel_path("/etc/passwd").is_err());
        assert!(safe_rel_path("C:/Windows/System32/bad.dll").is_err());
        assert!(safe_rel_path("foo\0bar").is_err());
        assert!(safe_rel_path("").is_err());
        assert_eq!(
            safe_rel_path("pipeline/platforms/macos.py").unwrap(),
            PathBuf::from("pipeline/platforms/macos.py")
        );
    }
}
