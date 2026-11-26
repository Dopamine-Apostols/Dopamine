//! macOS platform backend (Apple Silicon ARM64 & Intel x86_64).

use super::{PlatformBackend, RunCmdFn};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const STEAM_APP_ID: &str = "291550";

fn brew_root() -> &'static str {
    if Path::new("/opt/homebrew").exists() {
        "/opt/homebrew"
    } else {
        "/usr/local"
    }
}

fn brew_prefix(pkg: &str) -> Option<PathBuf> {
    for base in ["/opt/homebrew/opt", "/usr/local/opt"] {
        let p = Path::new(base).join(pkg);
        if p.exists() {
            return Some(p);
        }
    }
    None
}

fn home_dir() -> PathBuf {
    std::env::var("HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("/"))
}

fn has_rust_target(triple: &str) -> bool {
    Command::new("rustup")
        .args(["target", "list", "--installed"])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| {
            String::from_utf8_lossy(&o.stdout)
                .lines()
                .any(|l| l.trim() == triple)
        })
        .unwrap_or(false)
}

pub struct MacOSPlatform {
    machine: String,
}

impl MacOSPlatform {
    pub fn new(machine: &str) -> Self {
        Self {
            machine: machine.to_lowercase(),
        }
    }

    pub fn clang_arch(&self) -> &'static str {
        if self.machine == "arm64" || self.machine == "aarch64" {
            "arm64"
        } else {
            "x86_64"
        }
    }
}

impl PlatformBackend for MacOSPlatform {
    fn name(&self) -> &'static str { "macos" }
    fn system(&self) -> &'static str { "Darwin" }
    fn machine(&self) -> &str { &self.machine }
    fn adoptium_os(&self) -> &'static str { "mac" }

    fn default_renderer(&self) -> &'static str {
        if self.clang_arch() == "arm64" { "metal" } else { "opengl" }
    }

    fn default_audio_mode(&self) -> &'static str {
        if self.clang_arch() == "arm64" { "async-helper" } else { "native" }
    }

    fn hxml_extra_defines(&self) -> Vec<&'static str> {
        vec!["dopamine_metal"]
    }

    fn extra_native_sources(&self, native_dir: &Path) -> Vec<PathBuf> {
        // Objective-C Apple Metal 2.4+ driver linked alongside Rust libdopamine_native.a
        vec![native_dir.join("macos").join("metal_driver.m")]
    }

    fn c_compiler(&self) -> String { "clang".into() }
    fn cxx_compiler(&self) -> String { "clang++".into() }

    fn steam_roots(&self) -> Vec<PathBuf> {
        vec![home_dir().join("Library/Application Support/Steam")]
    }

    fn default_data_dir(&self) -> PathBuf {
        home_dir().join("Library/Application Support/DopamineBH")
    }

    fn haxe_archive_name(&self, version: &str) -> String {
        format!("haxe-{version}-osx.tar.gz")
    }

    fn jre_bin_rel(&self) -> PathBuf {
        PathBuf::from("Contents/Home/bin/java")
    }

    fn hashlink_base_flags(&self, staged: &Path, arch: &str) -> Vec<String> {
        let brew = brew_root();
        vec![
            "-O3".into(), "-std=c11".into(), "-fPIC".into(), "-DLIBHL_EXPORTS".into(), "-DHL_STATIC".into(),
            format!("-I{}", staged.join("src").display()),
            format!("-I{}", staged.join("include").display()),
            "-arch".into(), arch.into(),
            format!("-I{brew}/include"),
            "-DGL_SILENCE_DEPRECATION".into(),
        ]
    }

    fn sdl2_cflags(&self) -> Vec<String> {
        vec![format!("-I{}/include/SDL2", brew_root())]
    }

    fn native_compile_flags(&self, hl_src_patched: &Path, native_dir: &Path) -> Vec<String> {
        vec![
            "-arch".into(), self.clang_arch().into(),
            "-O3".into(), "-fPIC".into(),
            format!("-I{}", hl_src_patched.join("src").display()),
            format!("-I{}", native_dir.join("common").display()),
            format!("-I{}", native_dir.display()),
            format!("-I{}/include", brew_root()),
            "-DDOPAMINE_HL_NATIVE".into(),
        ]
    }

    fn hlc_compile_flags(&self, hlc_dir: &Path, hl_src_patched: &Path, _cc: &str) -> Vec<String> {
        vec![
            "-arch".into(), self.clang_arch().into(),
            "-O2".into(), "-Wno-everything".into(), "-DHL_THREADS".into(),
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
        let native_dir = root.join("native");
        let common_dir = native_dir.join("common");
        let macos_dir = native_dir.join("macos");

        let fw_bin = out_dir.join("Adobe AIR.framework/Versions/1.0/Adobe AIR_64");
        if let Some(p) = fw_bin.parent() {
            fs::create_dir_all(p).map_err(|e| e.to_string())?;
        }
        let install_name = "@rpath/Adobe AIR.framework/Versions/1.0/Adobe AIR_64";

        // 1. Build native arm64 Rust FRE shim cdylib
        run_cmd(
            &[
                "cargo".into(), "build".into(), "--release".into(), "--offline".into(),
                "-p".into(), "dopamine-fre".into(),
            ],
            root,
        )?;
        let rust_fre_arm64 = root.join("target/release/libdopamine_fre.dylib");

        // 2. Build x86_64 slice (Rust if x86_64-apple-darwin target is installed, else clang fallback for Rosetta slice)
        let x64_fre_tmp = out_dir.join("libdopamine_fre_x86_64.dylib");
        let has_x64_rust = has_rust_target("x86_64-apple-darwin");
        if has_x64_rust {
            run_cmd(
                &[
                    "cargo".into(), "build".into(), "--release".into(), "--offline".into(),
                    "--target".into(), "x86_64-apple-darwin".into(),
                    "-p".into(), "dopamine-fre".into(),
                ],
                root,
            )?;
            fs::copy(root.join("target/x86_64-apple-darwin/release/libdopamine_fre.dylib"), &x64_fre_tmp)
                .map_err(|e| e.to_string())?;
        } else {
            run_cmd(
                &[
                    "clang".into(), "-O3".into(), "-dynamiclib".into(), "-arch".into(), "x86_64".into(),
                    "-install_name".into(), install_name.into(),
                    format!("-I{}", common_dir.display()),
                    common_dir.join("dopamine_fre.c").to_string_lossy().into_owned(),
                    "-o".into(), x64_fre_tmp.to_string_lossy().into_owned(),
                ],
                root,
            )?;
        }

        // Combine arm64 (Rust) + x86_64 into universal Adobe AIR_64 framework binary
        run_cmd(
            &[
                "lipo".into(), "-create".into(),
                rust_fre_arm64.to_string_lossy().into_owned(),
                x64_fre_tmp.to_string_lossy().into_owned(),
                "-output".into(), fw_bin.to_string_lossy().into_owned(),
            ],
            root,
        )?;
        let _ = fs::remove_file(&x64_fre_tmp);
        run_cmd(
            &[
                "install_name_tool".into(), "-id".into(), install_name.into(),
                fw_bin.to_string_lossy().into_owned(),
            ],
            root,
        )?;
        results.insert("fre_shim".into(), fw_bin.clone());

        // 3. Build x86_64 out-of-process Wwise audio helper
        let audio_helper = out_dir.join("dopamine-audio-helper");
        if has_x64_rust {
            run_cmd(
                &[
                    "cargo".into(), "build".into(), "--release".into(), "--offline".into(),
                    "--target".into(), "x86_64-apple-darwin".into(),
                    "-p".into(), "dopamine-audio-helper".into(),
                ],
                root,
            )?;
            fs::copy(
                root.join("target/x86_64-apple-darwin/release/dopamine-audio-helper"),
                &audio_helper,
            )
            .map_err(|e| e.to_string())?;
        } else {
            run_cmd(
                &[
                    "clang".into(), "-O3".into(), "-arch".into(), "x86_64".into(),
                    format!("-I{}", common_dir.display()),
                    macos_dir.join("audio_helper_macos.c").to_string_lossy().into_owned(),
                    fw_bin.to_string_lossy().into_owned(),
                    "-Wl,-rpath,@executable_path".into(),
                    "-o".into(), audio_helper.to_string_lossy().into_owned(),
                    "-ldl".into(), "-lpthread".into(),
                ],
                root,
            )?;
        }
        results.insert("audio_helper".into(), audio_helper);
        Ok(results)
    }

    fn link_prefix_flags(&self) -> Vec<String> {
        vec!["-arch".into(), self.clang_arch().into()]
    }

    fn link_flags(&self, out_dir: &Path) -> Vec<String> {
        let mut flags = Vec::new();
        let fw_bin = out_dir.join("Adobe AIR.framework/Versions/1.0/Adobe AIR_64");
        if fw_bin.exists() {
            flags.push(fw_bin.to_string_lossy().into_owned());
        }
        for pkg in ["sdl2-compat", "sdl2", "libpng", "jpeg-turbo", "libuv", "zlib"] {
            if let Some(p) = brew_prefix(pkg) {
                let lib = p.join("lib");
                if lib.is_dir() {
                    flags.push(format!("-L{}", lib.display()));
                    flags.push(format!("-Wl,-rpath,{}", lib.display()));
                }
            }
        }
        for f in [
            "-Wl,-rpath,@executable_path",
            "-lSDL2", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl", "-lc++",
            "-framework", "OpenGL",
            "-framework", "Metal",
            "-framework", "QuartzCore",
            "-framework", "Cocoa",
            "-framework", "IOKit",
            "-framework", "CoreFoundation",
            "-framework", "CoreVideo",
            "-framework", "Security",
            "-framework", "AppKit",
        ] {
            flags.push(f.into());
        }
        flags
    }

    fn launch_env_extras(
        &self,
        resources_dir: &Path,
        client_dir: &Path,
        env: &mut HashMap<String, String>,
        offline: bool,
    ) {
        if !offline {
            env.entry("SteamAppId".into()).or_insert_with(|| STEAM_APP_ID.into());
            env.entry("SteamGameId".into()).or_insert_with(|| STEAM_APP_ID.into());
        }
        let steam_ane = resources_dir.join("META-INF/AIR/extensions/SteamAir/META-INF/ANE/MacOS-x86-64");
        let steam_fw = steam_ane.join("SteamAir.framework");
        let mut extra_paths = vec![client_dir.to_string_lossy().into_owned()];
        for p in [&steam_fw, &steam_ane] {
            if p.is_dir() {
                extra_paths.push(p.to_string_lossy().into_owned());
            }
        }
        if let Some(cur) = env.get("DYLD_FALLBACK_LIBRARY_PATH") {
            if !cur.is_empty() {
                extra_paths.push(cur.clone());
            }
        }
        env.insert("DYLD_FALLBACK_LIBRARY_PATH".into(), extra_paths.join(":"));
    }
}
