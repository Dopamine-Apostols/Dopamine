//! Strictly isolated per-OS build, link, helper, Steam discovery, and launch env backends.

pub mod linux;
pub mod macos;
pub mod windows;

use std::collections::HashMap;
use std::path::{Path, PathBuf};

pub type RunCmdFn<'a> = &'a dyn Fn(&[String], &Path) -> Result<(), String>;

pub trait PlatformBackend: Send + Sync {
    fn name(&self) -> &'static str;
    fn system(&self) -> &'static str;
    fn machine(&self) -> &str;
    fn exe_suffix(&self) -> &'static str { "" }
    fn default_renderer(&self) -> &'static str { "opengl" }
    fn heaps_driver(&self) -> &'static str { "sdl" }
    fn adoptium_os(&self) -> &'static str { "linux" }
    fn default_audio_mode(&self) -> &'static str { "native" }
    fn hxml_extra_defines(&self) -> Vec<&'static str> { vec![] }

    fn arch_tag(&self) -> String {
        let m = self.machine().to_lowercase();
        if m == "arm64" || m == "aarch64" {
            "arm64".into()
        } else {
            m
        }
    }

    fn client_binary_name(&self) -> String {
        format!("DopamineBH{}", self.exe_suffix())
    }

    fn c_compiler(&self) -> String;
    fn cxx_compiler(&self) -> String;
    fn steam_roots(&self) -> Vec<PathBuf>;
    fn default_data_dir(&self) -> PathBuf;
    fn haxe_archive_name(&self, version: &str) -> String;
    fn jre_bin_rel(&self) -> PathBuf;
    fn hashlink_base_flags(&self, staged: &Path, arch: &str) -> Vec<String>;
    fn sdl2_cflags(&self) -> Vec<String>;
    fn extra_native_sources(&self, _native_dir: &Path) -> Vec<PathBuf> { vec![] }
    fn native_compile_flags(&self, hl_src_patched: &Path, native_dir: &Path) -> Vec<String>;
    fn hlc_compile_flags(&self, hlc_dir: &Path, hl_src_patched: &Path, cc: &str) -> Vec<String>;
    fn build_native_helpers(
        &self,
        root: &Path,
        out_dir: &Path,
        run_cmd: RunCmdFn<'_>,
    ) -> Result<HashMap<String, PathBuf>, String>;
    fn link_prefix_flags(&self) -> Vec<String>;
    fn link_flags(&self, out_dir: &Path) -> Vec<String>;
    fn launch_env_extras(
        &self,
        _resources_dir: &Path,
        _client_dir: &Path,
        _env: &mut HashMap<String, String>,
        _offline: bool,
    ) {
    }
}

pub fn get_platform(system: &str, machine: &str) -> Box<dyn PlatformBackend> {
    match system {
        "Darwin" | "macos" => Box::new(macos::MacOSPlatform::new(machine)),
        "Windows" | "windows" => Box::new(windows::WindowsPlatform::new(machine)),
        _ => Box::new(linux::LinuxPlatform::new(machine)),
    }
}

pub fn current() -> Box<dyn PlatformBackend> {
    let sys = if cfg!(target_os = "macos") {
        "Darwin"
    } else if cfg!(target_os = "windows") {
        "Windows"
    } else {
        "Linux"
    };
    let mach = if cfg!(target_arch = "aarch64") {
        "arm64"
    } else if cfg!(target_arch = "x86_64") {
        "x86_64"
    } else {
        std::env::consts::ARCH
    };
    get_platform(sys, mach)
}
