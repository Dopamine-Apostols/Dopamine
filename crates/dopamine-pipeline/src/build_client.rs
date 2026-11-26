//! End-to-end cross-platform DopamineBH native client builder (Rust).

use crate::{hashlink_patch, overlay, paths, platforms, sha256, symbol_bridge, toolchain};
use flate2::read::ZlibDecoder;
use serde_json::json;
use std::collections::{HashMap, HashSet};
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

pub const REF_VERSION: &str = "11.01.36";
pub const TOTAL_STEPS: u32 = 8;

fn step(n: u32, msg: &str) {
    println!("step {n}/{TOTAL_STEPS}: {msg}");
}

fn python_bin() -> &'static str {
    if cfg!(windows) { "python" } else { "python3" }
}

pub fn run_cmd(
    cmd: &[String],
    cwd: &Path,
    env: Option<&HashMap<String, String>>,
    log: Option<&Path>,
) -> Result<(), String> {
    if cmd.is_empty() {
        return Err("empty command".into());
    }
    if let Some(lp) = log {
        if let Some(p) = lp.parent() {
            let _ = fs::create_dir_all(p);
        }
    }
    let mut c = Command::new(&cmd[0]);
    c.args(&cmd[1..])
        .current_dir(cwd)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(e) = env {
        c.env_clear().envs(e);
    }
    let mut child = c.spawn().map_err(|e| format!("failed spawning {}: {e}", cmd[0]))?;
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();

    let mut log_file = log.and_then(|lp| OpenOptions::new().create(true).append(true).open(lp).ok());
    if let Some(ref mut f) = log_file {
        let _ = writeln!(f, "\n--- {}", cmd.join(" "));
    }

    let err_handle = stderr.map(|se| {
        std::thread::spawn(move || {
            let mut lines = Vec::new();
            for line in BufReader::new(se).lines().map_while(Result::ok) {
                lines.push(line);
            }
            lines
        })
    });

    let mut tail: Vec<String> = Vec::new();
    if let Some(so) = stdout {
        for line in BufReader::new(so).lines().map_while(Result::ok) {
            if let Some(ref mut f) = log_file {
                let _ = writeln!(f, "{line}");
            }
            let preview: String = line.chars().take(240).collect();
            println!("  | {preview}");
            tail.push(line);
            if tail.len() > 40 {
                tail.remove(0);
            }
        }
    }

    if let Some(h) = err_handle {
        if let Ok(err_lines) = h.join() {
            for line in err_lines {
                if let Some(ref mut f) = log_file {
                    let _ = writeln!(f, "{line}");
                }
                let preview: String = line.chars().take(240).collect();
                println!("  | {preview}");
                tail.push(line);
                if tail.len() > 40 {
                    tail.remove(0);
                }
            }
        }
    }

    let status = child.wait().map_err(|e| format!("wait failed: {e}"))?;
    if !status.success() {
        let head = cmd.iter().take(4).cloned().collect::<Vec<_>>().join(" ");
        let start = tail.len().saturating_sub(25);
        return Err(format!(
            "Command failed (exit {:?}): {head}\n{}",
            status.code(),
            tail[start..].join("\n")
        ));
    }
    Ok(())
}

fn symlink_force(link: &Path, target: &Path) -> Result<(), String> {
    if let Some(p) = link.parent() {
        fs::create_dir_all(p).map_err(|e| e.to_string())?;
    }
    if link.symlink_metadata().is_ok() {
        if link.is_dir() && !link.symlink_metadata().map(|m| m.file_type().is_symlink()).unwrap_or(false) {
            fs::remove_dir_all(link).map_err(|e| e.to_string())?;
        } else {
            fs::remove_file(link).map_err(|e| e.to_string())?;
        }
    }
    #[cfg(unix)]
    std::os::unix::fs::symlink(target, link).map_err(|e| e.to_string())?;
    #[cfg(windows)]
    {
        if target.is_dir() {
            std::os::windows::fs::symlink_dir(target, link).map_err(|e| e.to_string())?;
        } else {
            std::os::windows::fs::symlink_file(target, link).map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

fn copy_hx_overlay(src: &Path, dst: &Path) -> Result<(), String> {
    fs::create_dir_all(dst).map_err(|e| e.to_string())?;
    let mut stack = vec![src.to_path_buf()];
    while let Some(dir) = stack.pop() {
        for entry in fs::read_dir(&dir).map_err(|e| e.to_string())? {
            let entry = entry.map_err(|e| e.to_string())?;
            let p = entry.path();
            if p.is_dir() {
                stack.push(p);
            } else if p.extension().and_then(|s| s.to_str()) == Some("hx") {
                let rel = p.strip_prefix(src).unwrap();
                let out = dst.join(rel);
                if let Some(parent) = out.parent() {
                    fs::create_dir_all(parent).map_err(|e| e.to_string())?;
                }
                fs::copy(&p, &out).map_err(|e| e.to_string())?;
            }
        }
    }
    Ok(())
}

fn sync_tree(src: &Path, dst: &Path) -> Result<(), String> {
    fs::create_dir_all(dst).map_err(|e| e.to_string())?;
    let mut want = HashSet::new();
    let mut stack = vec![src.to_path_buf()];
    while let Some(dir) = stack.pop() {
        for entry in fs::read_dir(&dir).map_err(|e| e.to_string())? {
            let entry = entry.map_err(|e| e.to_string())?;
            let p = entry.path();
            if p.file_name().and_then(|s| s.to_str()) == Some("__pycache__") {
                continue;
            }
            if p.is_dir() {
                stack.push(p);
            } else {
                let rel = p.strip_prefix(src).unwrap().to_path_buf();
                want.insert(rel.clone());
                let out = dst.join(&rel);
                let same = out.exists()
                    && fs::metadata(&out).map(|m| m.len()).ok() == fs::metadata(&p).map(|m| m.len()).ok()
                    && fs::read(&out).ok() == fs::read(&p).ok();
                if !same {
                    if let Some(parent) = out.parent() {
                        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
                    }
                    fs::copy(&p, &out).map_err(|e| e.to_string())?;
                }
            }
        }
    }
    let mut dst_stack = vec![dst.to_path_buf()];
    while let Some(dir) = dst_stack.pop() {
        for entry in fs::read_dir(&dir).map_err(|e| e.to_string())? {
            let entry = entry.map_err(|e| e.to_string())?;
            let p = entry.path();
            if p.is_dir() {
                dst_stack.push(p);
            } else if let Ok(rel) = p.strip_prefix(dst) {
                if !want.contains(rel) {
                    let _ = fs::remove_file(&p);
                }
            }
        }
    }
    Ok(())
}

fn read_u30(data: &[u8], pos: &mut usize) -> Option<usize> {
    let mut val = 0usize;
    for shift in (0..35).step_by(7) {
        let b = *data.get(*pos)?;
        *pos += 1;
        val |= ((b & 0x7F) as usize) << shift;
        if (b & 0x80) == 0 {
            return Some(val);
        }
    }
    Some(val)
}

/// Extract ABC constant pool strings from a SWF file (FWS/CWS, DoABC tags 72 & 82).
pub fn extract_swf_strings(swf_path: &Path) -> HashSet<String> {
    let mut strings = HashSet::new();
    let Ok(data) = fs::read(swf_path) else { return strings };
    if data.len() < 12 { return strings; }
    let body = if &data[..3] == b"CWS" {
        let mut dec = ZlibDecoder::new(&data[8..]);
        let mut out = Vec::new();
        if dec.read_to_end(&mut out).is_err() { return strings; }
        out
    } else {
        data[8..].to_vec()
    };
    // Skip SWF RECT + frameRate (2) + frameCount (2)
    if body.is_empty() { return strings; }
    let nbits = (body[0] >> 3) as usize;
    let rect_bytes = (5 + nbits * 4 + 7) / 8;
    let mut pos = rect_bytes + 4;
    while pos + 2 <= body.len() {
        let hdr = u16::from_le_bytes([body[pos], body[pos + 1]]);
        pos += 2;
        let tag_type = hdr >> 6;
        let mut tag_len = (hdr & 0x3F) as usize;
        if tag_len == 0x3F {
            if pos + 4 > body.len() { break; }
            tag_len = u32::from_le_bytes(body[pos..pos + 4].try_into().unwrap()) as usize;
            pos += 4;
        }
        if pos + tag_len > body.len() { break; }
        let tag = &body[pos..pos + tag_len];
        pos += tag_len;
        if tag_type == 82 || tag_type == 72 {
            let mut p = 0usize;
            if tag_type == 82 {
                if tag.len() < 5 { continue; }
                p = 4; // flags
                while p < tag.len() && tag[p] != 0 { p += 1; }
                p += 1; // NUL
            }
            if p + 4 > tag.len() { continue; }
            p += 4; // minor/major version
            let skip_u30_list = |d: &[u8], off: &mut usize| -> Option<()> {
                let cnt = read_u30(d, off)?;
                for _ in 1..cnt { read_u30(d, off)?; }
                Some(())
            };
            if skip_u30_list(tag, &mut p).is_none() { continue; } // int_pool
            if skip_u30_list(tag, &mut p).is_none() { continue; } // uint_pool
            let Some(dcnt) = read_u30(tag, &mut p) else { continue };
            if dcnt > 1 { p = p.saturating_add((dcnt - 1) * 8); }
            let Some(scnt) = read_u30(tag, &mut p) else { continue };
            for _ in 1..scnt {
                let Some(slen) = read_u30(tag, &mut p) else { break };
                if p + slen > tag.len() { break; }
                if let Ok(s) = std::str::from_utf8(&tag[p..p + slen]) {
                    strings.insert(s.to_string());
                }
                p += slen;
            }
        }
    }
    strings
}

fn ensure_hashlink_libs(root: &Path) -> Result<hashlink_patch::HashLinkArtifacts, String> {
    let plat = platforms::current();
    let out = root.join("build").join(format!("hashlink-{}", plat.arch_tag()));
    hashlink_patch::build_native_hl_static(&root.join(".tools/hashlink-src"), &out)
}

fn stage_work_tree(root: &Path, work: &Path, info: &paths::InstallInfo) -> Result<String, String> {
    fs::create_dir_all(work).map_err(|e| e.to_string())?;
    let ver = if info.game_version == "unknown" {
        "11.01.local".to_string()
    } else {
        info.game_version.clone()
    };

    symlink_force(&work.join(".tools"), &root.join(".tools"))?;
    for sub in ["tools", "port"] {
        sync_tree(&root.join("engine").join(sub), &work.join(sub))?;
    }

    let sym_dst = work.join("client/symbols");
    fs::create_dir_all(&sym_dst).map_err(|e| e.to_string())?;
    for entry in fs::read_dir(root.join("engine/symbols")).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let p = entry.path();
        let name = p.file_name().and_then(|s| s.to_str()).unwrap_or("");
        if name.ends_with(".json") && !name.starts_with("10.11_to_") && !name.ends_with(".recovered.json") {
            fs::copy(&p, sym_dst.join(name)).map_err(|e| e.to_string())?;
        }
    }

    let vnames_dir = work.join("build/version-names");
    fs::create_dir_all(&vnames_dir).map_err(|e| e.to_string())?;
    let ref_vnames = root.join("engine/symbols").join(format!("10.11_to_{REF_VERSION}.json"));
    if ref_vnames.exists() {
        fs::copy(&ref_vnames, vnames_dir.join(ref_vnames.file_name().unwrap())).map_err(|e| e.to_string())?;
    }

    let ver_dir = work.join("versions").join(&ver);
    fs::create_dir_all(&ver_dir).map_err(|e| e.to_string())?;
    let swf_dst = ver_dir.join("BrawlhallaAir.swf");
    let same_swf = swf_dst.exists()
        && fs::metadata(&swf_dst).map(|m| m.len()).ok() == Some(info.swf_size)
        && sha256::sha256_file(&swf_dst).ok().as_deref() == Some(info.swf_sha256.as_str());
    if !same_swf {
        fs::copy(&info.swf_path, &swf_dst).map_err(|e| e.to_string())?;
    }
    Ok(ver)
}

fn decompile_and_bridge(
    root: &Path,
    work: &Path,
    ver: &str,
    log: &Path,
) -> Result<HashMap<String, String>, String> {
    let java = toolchain::java_bin(root).to_string_lossy().into_owned();
    let ffdec = toolchain::ffdec_jar(root).to_string_lossy().into_owned();
    let mut env: HashMap<String, String> = std::env::vars().collect();
    env.insert("DOPAMINE_JAVA".into(), java);
    env.insert("FFDEC_JAR".into(), ffdec.clone());
    env.insert("PYTHONUTF8".into(), "1".into());

    // Pass 1: FFDec rename + export + build local symbol map
    run_cmd(
        &[
            python_bin().into(), "-u".into(),
            work.join("tools/export_as3.py").to_string_lossy().into_owned(),
            "--version".into(), ver.into(), "--ffdec".into(), ffdec.clone(),
            "--no-fixups".into(), "--update-map".into(),
        ],
        work,
        Some(&env),
        Some(log),
    )?;

    let sym_dir = work.join("client/symbols");
    let local_sym = sym_dir.join(format!("{ver}.json"));
    let ref_sym = root.join("engine/symbols").join(format!("{REF_VERSION}.json"));
    let ref_aliases = root.join("engine/symbols").join(format!("{REF_VERSION}.aliases.json"));
    let ref_vnames = root.join("engine/symbols").join(format!("10.11_to_{REF_VERSION}.json"));
    let ref_recovered = root.join("engine/symbols").join(format!("{REF_VERSION}.recovered.json"));

    let mut ref_to_local = HashMap::new();
    let local_aliases_path = sym_dir.join(format!("{ver}.aliases.json"));
    let local_vnames_path = work.join("build/version-names").join(format!("10.11_to_{ver}.json"));
    let local_recovered_path = work.join("build").join(format!("recovered-{ver}.json"));

    if ver == REF_VERSION {
        fs::copy(&ref_recovered, &local_recovered_path).map_err(|e| e.to_string())?;
    } else {
        let renamed_swf = work.join("build/as3").join(ver).join("ffdec/renamed.swf");
        let swf_strings = extract_swf_strings(&renamed_swf);
        ref_to_local = symbol_bridge::build_ref_to_local(&ref_sym, &local_sym)?;

        let (aliases_data, n_ok, n_skip) = symbol_bridge::bridge_aliases(
            &ref_sym,
            &ref_aliases,
            &local_sym,
            ver,
            Some(&swf_strings),
        )?;
        fs::write(&local_aliases_path, format!("{}\n", serde_json::to_string_pretty(&aliases_data).unwrap()))
            .map_err(|e| e.to_string())?;

        let (vnames_data, n_map, n_drop) =
            symbol_bridge::bridge_version_names(&ref_vnames, &ref_to_local, ver)?;
        fs::write(&local_vnames_path, format!("{}\n", serde_json::to_string(&vnames_data).unwrap()))
            .map_err(|e| e.to_string())?;

        let rec_data = symbol_bridge::bridge_recovered_edits(&ref_recovered, &ref_to_local, &aliases_data)?;
        let n_rec = rec_data.as_object().map(|m| m.len()).unwrap_or(0);
        fs::write(&local_recovered_path, format!("{}\n", serde_json::to_string_pretty(&rec_data).unwrap()))
            .map_err(|e| e.to_string())?;

        println!(
            "  | [Rust] symbol bridge {REF_VERSION} -> {ver}: {} symbols, {n_ok} aliases ({n_skip} skipped), {n_map} version names ({n_drop} dropped), {n_rec} recovered edits",
            ref_to_local.len()
        );
    }

    // Pass 2: Apply aliases + as3_fixups
    run_cmd(
        &[
            python_bin().into(), "-u".into(),
            work.join("tools/export_as3.py").to_string_lossy().into_owned(),
            "--version".into(), ver.into(), "--ffdec".into(), ffdec,
        ],
        work,
        Some(&env),
        Some(log),
    )?;

    // Apply recovered method edits
    let export_aliased = work.join("build/as3").join(ver).join("ffdec/export-aliased/scripts");
    let recovered_out = work.join("src/as3-recovered").join(ver);
    if recovered_out.exists() {
        fs::remove_dir_all(&recovered_out).map_err(|e| e.to_string())?;
    }
    run_cmd(
        &[
            python_bin().into(), "-u".into(),
            work.join("tools/recovered_edits.py").to_string_lossy().into_owned(),
            "apply".into(), "--edits".into(), local_recovered_path.to_string_lossy().into_owned(),
            "--ffdec".into(), export_aliased.to_string_lossy().into_owned(),
            "--out".into(), recovered_out.to_string_lossy().into_owned(),
        ],
        work,
        Some(&env),
        Some(log),
    )?;

    Ok(ref_to_local)
}

fn convert_to_haxe_and_heaps(
    root: &Path,
    work: &Path,
    ver: &str,
    log: &Path,
    force: bool,
) -> Result<(PathBuf, PathBuf, PathBuf, PathBuf), String> {
    let raw_game = work.join("build/official-game");
    let openfl_engine = work.join("build/official-openfl");
    let plat = platforms::current();
    let henv = toolchain::haxe_env(root, &[("PYTHONUTF8", "1"), ("BH_PORT_HEAPS_DRIVER", plat.heaps_driver())]);

    let aliases_file = work.join("client/symbols").join(format!("{ver}.aliases.json"));
    let aliases_key = if aliases_file.exists() {
        sha256::sha256_file(&aliases_file).unwrap_or_else(|_| "none".into())
    } else {
        "none".into()
    };
    let stamp_file = raw_game.join(".dopamine-aliases.sha256");
    let cache_ok = !force
        && raw_game.join("bh-raw-game.txt").exists()
        && openfl_engine.join("runtime/flash/display/Sprite.hx").is_file()
        && fs::read_to_string(&stamp_file).map(|s| s.trim() == aliases_key).unwrap_or(false);

    if !cache_ok {
        let _ = fs::remove_dir_all(&raw_game);
        let _ = fs::remove_dir_all(&openfl_engine);
        run_cmd(
            &[
                python_bin().into(), "-u".into(),
                work.join("tools/port_version_build.py").to_string_lossy().into_owned(),
                "run".into(), "--version".into(), ver.into(), "--".into(),
                "port_raw_export.py".into(),
                "--out".into(), raw_game.to_string_lossy().into_owned(),
                "--openfl-engine".into(), openfl_engine.to_string_lossy().into_owned(),
                "--openfl-only".into(), "--no-build".into(), "--convert".into(), "--game-only".into(),
            ],
            work,
            Some(&henv),
            Some(log),
        )?;
        fs::write(&stamp_file, format!("{aliases_key}\n")).map_err(|e| e.to_string())?;
    } else {
        println!("  | Reusing cached Haxe conversion in {} (pass --force to reconvert)", raw_game.display());
        run_cmd(
            &[
                python_bin().into(), "-u".into(),
                work.join("tools/port_version_build.py").to_string_lossy().into_owned(),
                "stage".into(), "--version".into(), ver.into(),
            ],
            work,
            Some(&henv),
            Some(log),
        )?;
        let stage_dir = work.join("build/version-tools").join(ver);
        let mut stages: Vec<PathBuf> = fs::read_dir(&stage_dir)
            .ok()
            .into_iter()
            .flatten()
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.is_dir() && p.join("STAGE.json").exists())
            .collect();
        stages.sort_by_key(|p| fs::metadata(p).and_then(|m| m.modified()).ok());
        stages.reverse();
        let staged_rt_root = stages
            .first()
            .map(|s| s.join("port/runtime"))
            .unwrap_or_else(|| work.join("port/runtime"));
        for sub in ["haxe", "haxe-hl"] {
            let rt_sub = staged_rt_root.join(sub);
            if rt_sub.is_dir() {
                copy_hx_overlay(&rt_sub, &openfl_engine.join("runtime"))?;
            }
        }
    }

    let openfl_src = toolchain::haxelib_dir(root, "openfl").join("src");
    let lime_src = toolchain::haxelib_dir(root, "lime").join("src");
    let game_src = fs::canonicalize(raw_game.join("src")).unwrap_or_else(|_| raw_game.join("src"));
    let game_posix = game_src.to_string_lossy().replace('\\', "/");
    let include_macro = format!("include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['{game_posix}', 'runtime'])");
    let build_hxml = [
        "--cwd .".to_string(),
        format!("--class-path {game_posix}"),
        "--class-path runtime".to_string(),
        format!("--class-path {}", openfl_src.to_string_lossy().replace('\\', "/")),
        format!("--class-path {}", lime_src.to_string_lossy().replace('\\', "/")),
        "--class-path lib-patches".to_string(),
        "-D openfl=9.5.2".to_string(),
        "-D lime=8.3.2".to_string(),
        "--macro lime._internal.macros.DefineMacro.run()".to_string(),
        "--macro openfl.utils._internal.ExtraParamsMacro.include()".to_string(),
        "--macro allowPackage('flash')".to_string(),
        format!("--macro {include_macro}"),
        "--main port.runtime.NativeMain".to_string(),
        "--hl bin/game.hl".to_string(),
    ]
    .join("\n")
        + "\n";
    fs::write(openfl_engine.join("build.hxml"), build_hxml).map_err(|e| e.to_string())?;
    symlink_force(&openfl_engine.join("lib/openfl"), &toolchain::haxelib_dir(root, "openfl"))?;

    let heaps_out = work.join("build").join(format!("port-heaps-{ver}")).join("e1");
    let openfl_abs = fs::canonicalize(&openfl_engine).unwrap_or(openfl_engine);
    if force || !heaps_out.join("types.xml").exists() {
        run_cmd(
            &[
                python_bin().into(), "-u".into(),
                work.join("tools/port_version_build.py").to_string_lossy().into_owned(),
                "run".into(), "--version".into(), ver.into(), "--".into(),
                "port_heaps_stubs.py".into(),
                "--game".into(), game_src.to_string_lossy().into_owned(),
                "--openfl-engine".into(), openfl_abs.to_string_lossy().into_owned(),
                "dump".into(),
            ],
            work,
            Some(&henv),
            Some(log),
        )?;
    }
    run_cmd(
        &[
            python_bin().into(), "-u".into(),
            work.join("tools/port_version_build.py").to_string_lossy().into_owned(),
            "run".into(), "--version".into(), ver.into(), "--".into(),
            "port_heaps_stubs.py".into(), "--stage-only".into(),
            "--game".into(), game_src.to_string_lossy().into_owned(),
            "--openfl-engine".into(), openfl_abs.to_string_lossy().into_owned(),
            "stubs".into(),
        ],
        work,
        Some(&henv),
        Some(log),
    )?;

    Ok((
        game_src,
        heaps_out.join("stubs"),
        heaps_out.join("runtime"),
        heaps_out.join("heaps-patched"),
    ))
}

fn prepare_clean_heaps_lib(
    root: &Path,
    work: &Path,
    heaps_patched: &Path,
    overlay_dir: &Path,
) -> Result<PathBuf, String> {
    let dst = work.join("build/heaps-clean");
    if !dst.exists() {
        sync_tree(&toolchain::haxelib_dir(root, "heaps"), &dst)?;
    }
    for src_root in [heaps_patched, overlay_dir] {
        if !src_root.is_dir() { continue; }
        let mut stack = vec![src_root.to_path_buf()];
        while let Some(dir) = stack.pop() {
            if let Ok(rd) = fs::read_dir(&dir) {
                for entry in rd.flatten() {
                    let p = entry.path();
                    if p.is_dir() {
                        stack.push(p);
                    } else if p.file_name().and_then(|s| s.to_str()).map(|s| s.ends_with(".hl.hx")).unwrap_or(false) {
                        if let Ok(rel) = p.strip_prefix(src_root) {
                            let _ = fs::remove_file(dst.join(rel));
                        }
                    }
                }
            }
        }
    }
    Ok(dst)
}

#[allow(clippy::too_many_arguments)]
fn compile_hlc_and_link(
    root: &Path,
    work: &Path,
    out_dir: &Path,
    game_src: &Path,
    stubs_dir: &Path,
    runtime_dir: &Path,
    heaps_patched: &Path,
    overlay_dir: &Path,
    hl: &hashlink_patch::HashLinkArtifacts,
    log: &Path,
) -> Result<PathBuf, String> {
    fs::create_dir_all(out_dir).map_err(|e| e.to_string())?;
    let hlc_dir = out_dir.join("c");
    if hlc_dir.exists() {
        fs::remove_dir_all(&hlc_dir).map_err(|e| e.to_string())?;
    }
    fs::create_dir_all(&hlc_dir).map_err(|e| e.to_string())?;

    let plat = platforms::current();
    let heaps_clean = prepare_clean_heaps_lib(root, work, heaps_patched, overlay_dir)?;
    let format_dir = toolchain::haxelib_dir(root, "format");
    let hlsdl_dir = toolchain::haxelib_dir(root, "hlsdl");

    let posix = |p: &Path| p.to_string_lossy().replace('\\', "/");
    let mut hxml_lines = vec![
        format!("--cwd {}", posix(work)),
        format!("--class-path {}", posix(game_src)),
        format!("--class-path {}", posix(stubs_dir)),
        format!("--class-path {}", posix(runtime_dir)),
        "--macro allowPackage('flash')".to_string(),
        format!("--macro include('', true, ['flash._std.*', 'port.runtime.FlashBoot'], ['{}'])", posix(game_src)),
        "--main port.engine.HeapsMain".to_string(),
        format!("--hl {}", posix(&hlc_dir.join("main.c"))),
        "-D hl-ver=1.15.0".to_string(),
        "-D hlsdl=1.15.0".to_string(),
        "-D heaps=2.1.0".to_string(),
        "-D format=3.7.1".to_string(),
        "-D bh_port_gc_marks".to_string(),
        "-D openfl_big_endian".to_string(),
    ];
    for d in plat.hxml_extra_defines() {
        hxml_lines.push(format!("-D {d}"));
    }
    hxml_lines.extend([
        format!("--class-path {}", posix(&heaps_clean)),
        format!("--class-path {}", posix(&format_dir)),
        format!("--class-path {}", posix(&hlsdl_dir)),
        format!("--class-path {}", posix(heaps_patched)),
        format!("--class-path {}", posix(overlay_dir)),
    ]);
    let hxml_path = out_dir.join("dopamine-hlc.hxml");
    fs::write(&hxml_path, hxml_lines.join("\n") + "\n").map_err(|e| e.to_string())?;

    // Step 7: Haxe -> HL/C
    step(7, "Compiling Haxe game + DopamineBH engine to HL/C AOT source");
    let t0 = Instant::now();
    let henv = toolchain::haxe_env(root, &[]);
    run_cmd(
        &[
            toolchain::haxe_bin(root).to_string_lossy().into_owned(),
            hxml_path.to_string_lossy().into_owned(),
        ],
        work,
        Some(&henv),
        Some(log),
    )?;
    println!("  | Haxe -> HL/C finished in {:.1}s", t0.elapsed().as_secs_f64());

    // Step 8: Build Rust dopamine-native staticlib + compile HL/C + link
    let cc = plat.c_compiler();
    step(8, &format!("Compiling Rust native runtime + HL/C ({cc} -O2) + linking patched HashLink"));
    let t1 = Instant::now();

    run_cmd(
        &[
            "cargo".into(), "build".into(), "--release".into(), "--offline".into(),
            "-p".into(), "dopamine-native".into(), "--features".into(), "hl-native".into(),
        ],
        root,
        None,
        Some(log),
    )?;
    let rust_native_a = root.join("target/release/libdopamine_native.a");
    if !rust_native_a.exists() {
        return Err(format!("Missing Rust staticlib: {}", rust_native_a.display()));
    }

    let bin_path = out_dir.join(plat.client_binary_name());
    let native_dir = root.join("native");
    let obj_dir = out_dir.join("obj");
    fs::create_dir_all(&obj_dir).map_err(|e| e.to_string())?;

    let common_flags = plat.native_compile_flags(&hl.src, &native_dir);
    let mut extra_objs = Vec::new();
    for src_path in plat.extra_native_sources(&native_dir) {
        let stem = src_path.file_stem().and_then(|s| s.to_str()).unwrap_or("extra");
        let obj = obj_dir.join(format!("{stem}.o"));
        let mut cmd = vec![cc.clone()];
        cmd.extend(common_flags.iter().cloned());
        if src_path.extension().and_then(|s| s.to_str()) == Some("m") {
            cmd.push("-fobjc-arc".into());
        }
        cmd.extend(["-c".into(), src_path.to_string_lossy().into_owned(), "-o".into(), obj.to_string_lossy().into_owned()]);
        run_cmd(&cmd, root, None, Some(log))?;
        extra_objs.push(obj);
    }

    let hlc_obj = obj_dir.join("hlc_main.o");
    let mut hlc_cmd = vec![cc.clone()];
    hlc_cmd.extend(plat.hlc_compile_flags(&hlc_dir, &hl.src, &cc));
    hlc_cmd.extend([
        "-c".into(),
        hlc_dir.join("main.c").to_string_lossy().into_owned(),
        "-o".into(),
        hlc_obj.to_string_lossy().into_owned(),
    ]);
    run_cmd(&hlc_cmd, root, None, Some(log))?;

    let mut link_cmd = vec![cc];
    link_cmd.extend(plat.link_prefix_flags());
    link_cmd.push(hlc_obj.to_string_lossy().into_owned());
    for o in &extra_objs {
        link_cmd.push(o.to_string_lossy().into_owned());
    }
    link_cmd.push(rust_native_a.to_string_lossy().into_owned());
    link_cmd.push(hl.libs.to_string_lossy().into_owned());
    link_cmd.push(hl.libhl.to_string_lossy().into_owned());
    link_cmd.push("-o".into());
    link_cmd.push(bin_path.to_string_lossy().into_owned());
    link_cmd.extend(plat.link_flags(out_dir));

    run_cmd(&link_cmd, root, None, Some(log))?;
    let size_mb = fs::metadata(&bin_path).map(|m| m.len() as f64 / (1024.0 * 1024.0)).unwrap_or(0.0);
    println!(
        "  | Native binary built in {:.1}s -> {} ({size_mb:.1} MB)",
        t1.elapsed().as_secs_f64(),
        bin_path.display()
    );
    Ok(bin_path)
}

pub fn build_all(
    root: &Path,
    game_dir: Option<&Path>,
    work_dir: Option<&Path>,
    out_dir: Option<&Path>,
    force: bool,
) -> Result<PathBuf, String> {
    let started = Instant::now();
    let work = work_dir
        .map(PathBuf::from)
        .unwrap_or_else(|| root.join("build/work"));
    let out = out_dir
        .map(PathBuf::from)
        .unwrap_or_else(|| root.join("build/client"));
    fs::create_dir_all(&work).map_err(|e| e.to_string())?;
    let work = fs::canonicalize(&work).unwrap_or(work);
    fs::create_dir_all(&out).map_err(|e| e.to_string())?;
    let out = fs::canonicalize(&out).unwrap_or(out);
    let log = work.join("dopamine-build.log");

    step(1, "Discovering and validating local Brawlhalla installation");
    let installs = paths::find_installs(game_dir);
    let Some(info) = installs.first() else {
        return Err("No Brawlhalla installation found. Pass --game <path-to-Brawlhalla>.".into());
    };
    println!(
        "  | Found Brawlhalla {} ({}) at {}",
        info.game_version,
        info.platform_kind,
        info.resources_dir.display()
    );
    println!(
        "  | SWF SHA-256: {}... ({} bytes)",
        &info.swf_sha256[..16.min(info.swf_sha256.len())],
        info.swf_size
    );

    step(2, "Building patched native HashLink runtime and Rust FRE/audio helpers");
    toolchain::ensure_haxelib_shim(root);
    let hl = ensure_hashlink_libs(root)?;
    let plat = platforms::current();
    let helper_runner = |cmd: &[String], cwd: &Path| run_cmd(cmd, cwd, None, Some(&log));
    let helpers = plat.build_native_helpers(root, &out, &helper_runner)?;
    let helper_names: Vec<&str> = helpers.keys().map(String::as_str).collect();
    println!(
        "  | HashLink libs: {}, {}; helpers: {}",
        hl.libhl.file_name().unwrap_or_default().to_string_lossy(),
        hl.libs.file_name().unwrap_or_default().to_string_lossy(),
        helper_names.join(", ")
    );

    step(3, "Staging local work directory and running FFDec decompiler");
    let ver = stage_work_tree(root, &work, info)?;

    step(4, "Bridging version symbols, applying aliases, fixups, and recovered edits");
    let ref_to_local = decompile_and_bridge(root, &work, &ver, &log)?;

    step(5, "Converting ActionScript 3 to native Haxe and generating Heaps Flash stand-ins");
    let (game_src, stubs_dir, runtime_dir, heaps_patched) =
        convert_to_haxe_and_heaps(root, &work, &ver, &log, force)?;

    step(6, "Applying DopamineBH engine overlay (precision pacer, P-core QoS, fast UDP, direct present)");
    let overlay_dir = overlay::assemble_official_overlay(
        root,
        &work,
        &game_src,
        &stubs_dir,
        &runtime_dir,
        &ref_to_local,
    )?;

    let bin_path = compile_hlc_and_link(
        root,
        &work,
        &out,
        &game_src,
        &stubs_dir,
        &runtime_dir,
        &heaps_patched,
        &overlay_dir,
        &hl,
        &log,
    )?;

    let secs = (started.elapsed().as_secs_f64() * 10.0).round() / 10.0;
    let unix_ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let manifest = json!({
        "game_version": info.game_version,
        "swf_sha256": info.swf_sha256,
        "resources_dir": info.resources_dir.to_string_lossy(),
        "binary": bin_path.to_string_lossy(),
        "arch": plat.arch_tag(),
        "os": plat.system(),
        "runtime": "rust",
        "built_at": format!("unix:{unix_ts}"),
        "build_seconds": secs,
    });
    fs::write(
        out.join("build-manifest.json"),
        format!("{}\n", serde_json::to_string_pretty(&manifest).unwrap()),
    )
    .map_err(|e| e.to_string())?;
    println!(
        "DopamineBH native build complete in {:.1}s -> {}",
        started.elapsed().as_secs_f64(),
        bin_path.display()
    );
    Ok(bin_path)
}
