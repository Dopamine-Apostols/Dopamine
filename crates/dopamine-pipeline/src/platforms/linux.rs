//! Linux platform backend (x86_64 & ARM64, OpenGL + Winelib Wine64 Wwise audio helper).

use super::{PlatformBackend, RunCmdFn};
use crate::toolchain::which_cmd;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const WINE_HELPER_WRAPPER: &str = r#"#!/bin/sh
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
WINE_DIR="$SCRIPT_DIR/wine-audio"

WINE_BIN="${DOPAMINE_WINE:-}"
if [ -z "$WINE_BIN" ]; then
    if command -v wine >/dev/null 2>&1; then
        WINE_BIN="$(command -v wine)"
    else
        for cand in \
            "$HOME/.local/share/Steam/compatibilitytools.d"/*/files/bin/wine \
            "/usr/share/steam/compatibilitytools.d"/*/files/bin/wine \
            "$HOME/.local/share/Steam/steamapps/common"/Proton*/files/bin/wine; do
            if [ -x "$cand" ]; then
                WINE_BIN="$cand"
                break
            fi
        done
    fi
fi

if [ -z "$WINE_BIN" ] || [ ! -x "$WINE_BIN" ]; then
    echo "dopamine-audio-helper: wine binary not found" >&2
    exit 127
fi

WINEPREFIX="${DOPAMINE_WINEPREFIX:-${XDG_CACHE_HOME:-$HOME/.cache}/dopaminebh/wineprefix}"
mkdir -p "$(dirname "$WINEPREFIX")"

export WINEPREFIX
export WINEARCH="${WINEARCH:-win64}"
export WINEDLLPATH="$WINE_DIR${WINEDLLPATH:+:$WINEDLLPATH}"
export WINEDEBUG="${WINEDEBUG:--all}"
export WINEDLLOVERRIDES="${WINEDLLOVERRIDES:-mscoree,mshtml=}"
unset DISPLAY
unset WAYLAND_DISPLAY

exec "$WINE_BIN" "$WINE_DIR/DopamineBH-Audio.exe.so" "$@"
"#;

fn home_dir() -> PathBuf {
    std::env::var("HOME").map(PathBuf::from).unwrap_or_else(|_| PathBuf::from("/"))
}

pub struct LinuxPlatform {
    machine: String,
}

impl LinuxPlatform {
    pub fn new(machine: &str) -> Self {
        Self { machine: machine.to_lowercase() }
    }
}

impl PlatformBackend for LinuxPlatform {
    fn name(&self) -> &'static str { "linux" }
    fn system(&self) -> &'static str { "Linux" }
    fn machine(&self) -> &str { &self.machine }
    fn default_audio_mode(&self) -> &'static str { "async-helper" }

    fn c_compiler(&self) -> String {
        std::env::var("CC")
            .ok()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| if which_cmd("clang").is_some() { "clang".into() } else { "cc".into() })
    }

    fn cxx_compiler(&self) -> String {
        std::env::var("CXX")
            .ok()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| if which_cmd("clang++").is_some() { "clang++".into() } else { "c++".into() })
    }

    fn steam_roots(&self) -> Vec<PathBuf> {
        let h = home_dir();
        vec![
            h.join(".steam/steam"),
            h.join(".local/share/Steam"),
            h.join(".var/app/com.valvesoftware.Steam/.local/share/Steam"),
        ]
    }

    fn default_data_dir(&self) -> PathBuf {
        std::env::var("XDG_DATA_HOME")
            .ok()
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| home_dir().join(".local/share"))
            .join("DopamineBH")
    }

    fn haxe_archive_name(&self, version: &str) -> String {
        format!("haxe-{version}-linux64.tar.gz")
    }

    fn jre_bin_rel(&self) -> PathBuf {
        PathBuf::from("bin/java")
    }

    fn hashlink_base_flags(&self, staged: &Path, _arch: &str) -> Vec<String> {
        vec![
            "-O3".into(), "-std=c11".into(), "-fPIC".into(), "-DLIBHL_EXPORTS".into(),
            "-DHL_STATIC".into(), "-D_GNU_SOURCE".into(),
            format!("-I{}", staged.join("src").display()),
            format!("-I{}", staged.join("include").display()),
        ]
    }

    fn sdl2_cflags(&self) -> Vec<String> {
        if let Ok(out) = Command::new("pkg-config").args(["--cflags", "sdl2"]).output() {
            if out.status.success() {
                let s = String::from_utf8_lossy(&out.stdout);
                let flags: Vec<String> = s.split_whitespace().map(str::to_string).collect();
                if !flags.is_empty() {
                    return flags;
                }
            }
        }
        vec!["-I/usr/include/SDL2".into()]
    }

    fn native_compile_flags(&self, hl_src_patched: &Path, native_dir: &Path) -> Vec<String> {
        vec![
            "-O3".into(), "-fPIC".into(), "-D_GNU_SOURCE".into(),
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

        // 1. Build Rust FRE shim cdylib -> libAdobeAIR.so
        run_cmd(
            &[
                "cargo".into(), "build".into(), "--release".into(), "--offline".into(),
                "-p".into(), "dopamine-fre".into(),
            ],
            root,
        )?;
        let fre_so = out_dir.join("libAdobeAIR.so");
        fs::copy(root.join("target/release/libdopamine_fre.so"), &fre_so).map_err(|e| e.to_string())?;
        results.insert("fre_shim".into(), fre_so);

        // 2. Optional Winelib Wine64 Wwise audio helper
        if let (Some(winegcc), Some(winebuild)) = (which_cmd("winegcc"), which_cmd("winebuild")) {
            let native_dir = root.join("native");
            let common_dir = native_dir.join("common");
            let linux_dir = native_dir.join("linux");
            let wine_dir = out_dir.join("wine-audio");
            let unix_dir = wine_dir.join("x86_64-unix");
            fs::create_dir_all(&unix_dir).map_err(|e| e.to_string())?;

            let spec_file = linux_dir.join("dopamine_air.spec");
            let air_dll = wine_dir.join("dopamine_air.dll");
            let air_so = wine_dir.join("dopamine_air.dll.so");
            let air_fake_pe = wine_dir.join("Adobe AIR.dll");
            let helper_exe = wine_dir.join("DopamineBH-Audio.exe");

            run_cmd(
                &[
                    winegcc.to_string_lossy().into_owned(), "-m64".into(), "-O2".into(), "-shared".into(),
                    spec_file.to_string_lossy().into_owned(),
                    format!("-I{}", common_dir.display()),
                    common_dir.join("dopamine_fre.c").to_string_lossy().into_owned(),
                    "-o".into(), air_dll.to_string_lossy().into_owned(),
                ],
                root,
            )?;
            fs::copy(&air_so, unix_dir.join("dopamine_air.dll.so")).map_err(|e| e.to_string())?;
            run_cmd(
                &[
                    winebuild.to_string_lossy().into_owned(), "--dll".into(), "--fake-module".into(), "-m64".into(),
                    "-E".into(), spec_file.to_string_lossy().into_owned(),
                    "-o".into(), air_fake_pe.to_string_lossy().into_owned(),
                ],
                root,
            )?;
            run_cmd(
                &[
                    winegcc.to_string_lossy().into_owned(), "-m64".into(), "-O2".into(),
                    format!("-I{}", common_dir.display()),
                    linux_dir.join("audio_helper_linux_wine.c").to_string_lossy().into_owned(),
                    "-lole32".into(), "-lws2_32".into(),
                    "-o".into(), helper_exe.to_string_lossy().into_owned(),
                ],
                root,
            )?;

            let wrapper = out_dir.join("dopamine-audio-helper");
            fs::write(&wrapper, WINE_HELPER_WRAPPER).map_err(|e| e.to_string())?;
            #[cfg(unix)]
            {
                use std::os::unix::fs::PermissionsExt;
                let _ = fs::set_permissions(&wrapper, fs::Permissions::from_mode(0o755));
            }
            results.insert("audio_helper".into(), wrapper);
        }
        Ok(results)
    }

    fn link_prefix_flags(&self) -> Vec<String> { vec![] }

    fn link_flags(&self, out_dir: &Path) -> Vec<String> {
        let mut flags = Vec::new();
        let fre_so = out_dir.join("libAdobeAIR.so");
        if fre_so.exists() {
            flags.push(fre_so.to_string_lossy().into_owned());
            flags.push("-Wl,-rpath,$ORIGIN".into());
        }
        for f in [
            "-Wl,--export-dynamic",
            "-lSDL2", "-lGL", "-lpng", "-ljpeg", "-lturbojpeg", "-luv", "-lz", "-lm", "-lpthread", "-ldl", "-lstdc++",
        ] {
            flags.push(f.into());
        }
        flags
    }
}
