//! Windows platform backend (x86_64, Direct3D 11/12).

use super::{PlatformBackend, RunCmdFn};
use crate::toolchain::which_cmd;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

pub struct WindowsPlatform {
    machine: String,
}

impl WindowsPlatform {
    pub fn new(machine: &str) -> Self {
        Self { machine: machine.to_lowercase() }
    }
}

impl PlatformBackend for WindowsPlatform {
    fn name(&self) -> &'static str { "windows" }
    fn system(&self) -> &'static str { "Windows" }
    fn machine(&self) -> &str { &self.machine }
    fn exe_suffix(&self) -> &'static str { ".exe" }
    fn default_renderer(&self) -> &'static str { "dx11" }
    fn heaps_driver(&self) -> &'static str { "dx" }
    fn adoptium_os(&self) -> &'static str { "windows" }

    fn c_compiler(&self) -> String {
        std::env::var("CC")
            .ok()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| if which_cmd("clang").is_some() { "clang".into() } else { "cl".into() })
    }

    fn cxx_compiler(&self) -> String {
        std::env::var("CXX")
            .ok()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| if which_cmd("clang++").is_some() { "clang++".into() } else { "cl".into() })
    }

    fn steam_roots(&self) -> Vec<PathBuf> {
        let pf86 = std::env::var("ProgramFiles(x86)").unwrap_or_else(|_| r"C:\Program Files (x86)".into());
        let pf = std::env::var("ProgramFiles").unwrap_or_else(|_| r"C:\Program Files".into());
        vec![PathBuf::from(pf86).join("Steam"), PathBuf::from(pf).join("Steam")]
    }

    fn default_data_dir(&self) -> PathBuf {
        std::env::var("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|_| PathBuf::from(r"C:\Users\Public\AppData\Local"))
            .join("DopamineBH")
    }

    fn haxe_archive_name(&self, version: &str) -> String {
        format!("haxe-{version}-win64.zip")
    }

    fn jre_bin_rel(&self) -> PathBuf {
        PathBuf::from("bin/java.exe")
    }

    fn hashlink_base_flags(&self, staged: &Path, _arch: &str) -> Vec<String> {
        vec![
            "-O3".into(), "-std=c11".into(), "-DLIBHL_EXPORTS".into(), "-DHL_STATIC".into(),
            format!("-I{}", staged.join("src").display()),
            format!("-I{}", staged.join("include").display()),
        ]
    }

    fn sdl2_cflags(&self) -> Vec<String> { vec![] }

    fn native_compile_flags(&self, hl_src_patched: &Path, native_dir: &Path) -> Vec<String> {
        vec![
            "-O3".into(),
            format!("-I{}", hl_src_patched.join("src").display()),
            format!("-I{}", native_dir.join("common").display()),
            format!("-I{}", native_dir.display()),
            "-DDOPAMINE_HL_NATIVE".into(),
        ]
    }

    fn hlc_compile_flags(&self, hlc_dir: &Path, hl_src_patched: &Path, cc: &str) -> Vec<String> {
        let warn = if cc.to_lowercase().contains("clang") { "-Wno-everything" } else { "-w" };
        vec![
            "-O2".into(), warn.into(), "-DHL_THREADS".into(),
            format!("-I{}", hlc_dir.display()),
            format!("-I{}", hl_src_patched.join("src").display()),
        ]
    }

    fn build_native_helpers(
        &self,
        root: &Path,
        out_dir: &Path,
        run_cmd: RunCmdFn<'_>,
    ) -> Result<HashMap<String, PathBuf>, String> {
        fs::create_dir_all(out_dir).map_err(|e| e.to_string())?;
        let mut results = HashMap::new();
        run_cmd(
            &[
                "cargo".into(), "build".into(), "--release".into(), "--offline".into(),
                "-p".into(), "dopamine-fre".into(),
            ],
            root,
        )?;
        let fre_dll = out_dir.join("Adobe AIR.dll");
        fs::copy(root.join("target/release/dopamine_fre.dll"), &fre_dll).map_err(|e| e.to_string())?;
        results.insert("fre_shim".into(), fre_dll);
        Ok(results)
    }

    fn link_prefix_flags(&self) -> Vec<String> { vec![] }

    fn link_flags(&self, out_dir: &Path) -> Vec<String> {
        let mut flags = Vec::new();
        let fre_dll = out_dir.join("Adobe AIR.dll");
        if fre_dll.exists() {
            flags.push(fre_dll.to_string_lossy().into_owned());
        }
        for f in ["-lws2_32", "-lwinmm", "-lpsapi", "-lshell32", "-luser32"] {
            flags.push(f.into());
        }
        flags
    }
}
