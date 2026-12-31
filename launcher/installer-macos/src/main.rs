mod deps;

include!(concat!(env!("OUT_DIR"), "/payload.rs"));

use deps::{
    arch_label, default_install_dir, is_apple_silicon, launch_installed_studio,
    probe_prerequisites, resolve_app_bundle_path, run_full_install, system_applications_dir,
    InstallOptions, PrereqStatus, APP_VERSION,
};
use dopamine_launcher_core::installer::{
    run_installer, status_row, CommonInstallOptions, ExtraFlagResult, InstallEvent,
    PlatformInstaller,
};
use dopamine_launcher_core::theme::{STATUS_OK, STATUS_WARN};
use eframe::egui::{self, Color32, Vec2};
use std::path::{Path, PathBuf};
use std::sync::mpsc::Sender;
use std::thread;

const ACCENT: Color32 = Color32::from_rgb(96, 165, 250);

struct MacosInstaller {
    install_rosetta: bool,
    prereqs: PrereqStatus,
}

impl MacosInstaller {
    fn new() -> Self {
        Self {
            install_rosetta: is_apple_silicon(),
            prereqs: probe_prerequisites(),
        }
    }
}

impl PlatformInstaller for MacosInstaller {
    fn window_title(&self) -> String {
        format!("DopamineBH Studio Setup v{APP_VERSION}")
    }

    fn window_size(&self) -> Vec2 {
        Vec2::new(780.0, 650.0)
    }

    fn min_window_size(&self) -> Vec2 {
        Vec2::new(680.0, 560.0)
    }

    fn accent_color(&self) -> Color32 {
        ACCENT
    }

    fn header_badge(&self) -> String {
        if is_apple_silicon() {
            format!("MACOS APPLE SILICON SETUP  v{APP_VERSION}")
        } else {
            format!("MACOS INTEL x64 SETUP  v{APP_VERSION}")
        }
    }

    fn subtitle(&self) -> String {
        format!(
            "Detected {} — installs DopamineBH Studio.app, checks Xcode CLT / Homebrew HashLink libraries / Python 3.11+, and bootstraps the portable Haxe/HashLink/Heaps/JRE/FFDec toolchain.",
            arch_label()
        )
    }

    fn payload_embedded(&self) -> bool {
        PAYLOAD_EMBEDDED
    }

    fn default_install_dir(&self) -> PathBuf {
        default_install_dir()
    }

    fn resolve_install_target(&self, dir: &Path) -> PathBuf {
        resolve_app_bundle_path(dir)
    }

    fn dir_arg_error(&self) -> &'static str {
        "--dir requires a directory or .app bundle path"
    }

    fn parse_extra_flag(&mut self, arg: &str) -> Option<Result<ExtraFlagResult, String>> {
        // macOS LaunchServices can pass a Process Serial Number flag when opening a .app bundle.
        if arg.starts_with("-psn_") {
            Some(Ok(ExtraFlagResult::Handled))
        } else if arg == "--skip-rosetta" {
            self.install_rosetta = false;
            Some(Ok(ExtraFlagResult::Handled))
        } else {
            None
        }
    }

    fn help_text(&self) -> String {
        format!(
            "DopamineBH Studio macOS Installer v{APP_VERSION}\n\
             Usage: DopamineBH-Setup-macos [options]\n\
               --silent          Run headlessly without opening GUI\n\
               --dir <path>      Install destination .app or folder (default: ~/Applications/DopamineBH Studio.app)\n\
               --skip-deps       Skip checking/installing Xcode CLT, Homebrew, libs & Python\n\
               --skip-rosetta    Skip checking/installing Rosetta 2 on Apple Silicon\n\
               --skip-toolchain  Skip running `dopamine.py setup`\n\
               --telemetry-opt-in  Enable anonymous post-session performance telemetry (default: on)\n\
               --no-telemetry      Disable anonymous performance telemetry\n\
               -h, --help        Show this help message"
        )
    }

    fn rescan_prerequisites(&mut self) {
        self.prereqs = probe_prerequisites();
    }

    fn prereq_badge(&self) -> Option<String> {
        Some(arch_label().to_string())
    }

    fn render_prerequisites(&self, ui: &mut egui::Ui) {
        let xcode_ok = self.prereqs.xcode_ok();
        let xcode_txt = match (&self.prereqs.xcode_clt_dir, &self.prereqs.clang_version) {
            (Some(d), Some(v)) => format!("{v} ({})", d.display()),
            _ => "Not found — will launch `xcode-select --install`".to_string(),
        };
        status_row(
            ui,
            "Xcode CLT",
            &xcode_txt,
            if xcode_ok { "OK" } else { "INSTALL" },
            if xcode_ok { STATUS_OK } else { STATUS_WARN },
        );

        let brew_ok = self.prereqs.brew_libs_ok();
        let brew_txt = match (
            &self.prereqs.brew_prefix,
            self.prereqs.missing_brew_libs.is_empty(),
        ) {
            (Some(p), true) => format!(
                "Ready at {} (sdl2, libpng, jpeg-turbo, libuv, zlib)",
                p.display()
            ),
            (Some(p), false) => format!(
                "Homebrew at {} — missing: {}",
                p.display(),
                self.prereqs.missing_brew_libs.join(", ")
            ),
            (None, _) => "Homebrew not found — will install Homebrew + HashLink libs".to_string(),
        };
        status_row(
            ui,
            "Homebrew + Libs",
            &brew_txt,
            if brew_ok { "OK" } else { "INSTALL" },
            if brew_ok { STATUS_OK } else { STATUS_WARN },
        );

        let py_ok = self.prereqs.python_exe.is_some();
        let py_txt = match (&self.prereqs.python_version, &self.prereqs.python_exe) {
            (Some(v), Some(p)) => format!("Python {v} ({})", p.display()),
            _ => "Not found — will install `python@3.12` via Homebrew".to_string(),
        };
        status_row(
            ui,
            "Python 3.11+",
            &py_txt,
            if py_ok { "OK" } else { "INSTALL" },
            if py_ok { STATUS_OK } else { STATUS_WARN },
        );

        if is_apple_silicon() {
            let ros_txt = if self.prereqs.rosetta_ok {
                "Installed (x86_64 Wwise audio helper ready)"
            } else {
                "Not installed — optional, needed only for Wwise audio helper"
            };
            status_row(
                ui,
                "Rosetta 2 (Wwise)",
                ros_txt,
                if self.prereqs.rosetta_ok {
                    "OK"
                } else {
                    "OPTIONAL"
                },
                if self.prereqs.rosetta_ok {
                    STATUS_OK
                } else {
                    STATUS_WARN
                },
            );
        }

        let bh_ok = self.prereqs.steam_game_dir.is_some();
        let bh_txt = match &self.prereqs.steam_game_dir {
            Some(p) => format!("Found at {}", p.display()),
            None => "Not detected yet (install Brawlhalla via Steam to build)".to_string(),
        };
        status_row(
            ui,
            "Steam Brawlhalla",
            &bh_txt,
            if bh_ok { "OK" } else { "INFO" },
            if bh_ok { STATUS_OK } else { STATUS_WARN },
        );
    }

    fn location_section_title(&self) -> &'static str {
        "Installation Destination & Components"
    }

    fn location_label(&self) -> &'static str {
        "App Bundle:"
    }

    fn location_presets(&self) -> Vec<(&'static str, PathBuf)> {
        vec![
            ("~/Applications", default_install_dir()),
            ("/Applications", system_applications_dir()),
        ]
    }

    fn render_options(&mut self, ui: &mut egui::Ui, common: &mut CommonInstallOptions) {
        ui.checkbox(
            &mut common.install_deps,
            "Install missing Homebrew dependencies (Python 3.12, sdl2-compat, libpng, jpeg-turbo, libuv, zlib)",
        );
        if is_apple_silicon() {
            ui.checkbox(
                &mut self.install_rosetta,
                "Install Rosetta 2 for out-of-process x86_64 Wwise audio helper (Apple Silicon)",
            );
        }
        ui.checkbox(
            &mut common.bootstrap_toolchain,
            "Bootstrap portable toolchain now (Haxe 4.3.7, HashLink 1.15, Heaps 2.1.0, JRE 21, FFDec)",
        );
    }

    fn spawn_install(
        &self,
        common: CommonInstallOptions,
        _gui_mode: bool,
        tx: Sender<InstallEvent>,
    ) -> thread::JoinHandle<()> {
        let opts = InstallOptions {
            common,
            install_rosetta: self.install_rosetta,
        };
        thread::spawn(move || {
            run_full_install(PAYLOAD_BYTES, opts, tx);
        })
    }

    fn launch_installed(
        &self,
        install_target: &Path,
        _python_exe: Option<&Path>,
    ) -> Result<(), String> {
        launch_installed_studio(install_target)
    }
}

fn main() -> eframe::Result<()> {
    run_installer(MacosInstaller::new())
}

#[cfg(test)]
mod tests {
    use super::*;
    use dopamine_launcher_core::installer::{parse_cli_args, InstallerApp, InstallerStage};
    use dopamine_launcher_core::theme::apply_theme;
    use std::sync::mpsc;

    fn make_installer(prereqs: PrereqStatus) -> MacosInstaller {
        MacosInstaller {
            install_rosetta: is_apple_silicon(),
            prereqs,
        }
    }

    #[test]
    fn parses_silent_cli_flags_and_ignores_macos_psn() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let args: Vec<String> = [
            "DopamineBH-Setup-macos",
            "-psn_0_123456",
            "--silent",
            "--dir",
            "/tmp/DopamineBH Studio.app",
            "--skip-deps",
            "--skip-rosetta",
            "--skip-toolchain",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect();
        let mut inst = MacosInstaller::new();
        let cli = parse_cli_args(&mut inst, &args).expect("parse");
        assert!(cli.silent);
        assert!(!cli.help);
        assert_eq!(
            cli.common.install_dir,
            PathBuf::from("/tmp/DopamineBH Studio.app")
        );
        assert!(!cli.common.install_deps);
        assert!(!inst.install_rosetta);
        assert!(!cli.common.bootstrap_toolchain);
        assert!(cli.common.telemetry_opt_in);

        let opt_out = parse_cli_args(
            &mut inst,
            &["bin".into(), "--silent".into(), "--no-telemetry".into()],
        )
        .expect("opt-out");
        assert!(!opt_out.common.telemetry_opt_in);
        assert!(inst.help_text().contains("--no-telemetry"));
    }

    #[test]
    fn parses_help_and_rejects_bad_flags() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let mut inst = make_installer(PrereqStatus::default());
        let help = parse_cli_args(&mut inst, &["bin".into(), "--help".into()]).expect("help");
        assert!(help.help);
        let dir_err = parse_cli_args(&mut inst, &["bin".into(), "--dir".into()]).unwrap_err();
        assert_eq!(dir_err, inst.dir_arg_error());
        assert!(parse_cli_args(&mut inst, &["bin".into(), "--bogus".into()]).is_err());
    }

    #[test]
    fn metadata_presets_and_launch_error_paths() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let mut inst = make_installer(PrereqStatus::default());
        assert!(inst.window_title().contains("DopamineBH Studio Setup"));
        assert_eq!(inst.window_size(), Vec2::new(780.0, 650.0));
        assert_eq!(inst.min_window_size(), Vec2::new(680.0, 560.0));
        assert_eq!(inst.accent_color(), ACCENT);
        assert!(inst.header_badge().contains("MACOS"));
        assert!(inst.subtitle().contains(arch_label()));
        assert_eq!(inst.payload_embedded(), PAYLOAD_EMBEDDED);
        assert_eq!(
            inst.resolve_install_target(Path::new("/Applications")),
            PathBuf::from("/Applications/DopamineBH Studio.app")
        );
        assert_eq!(inst.prereq_badge().as_deref(), Some(arch_label()));
        assert_eq!(
            inst.location_section_title(),
            "Installation Destination & Components"
        );
        assert_eq!(inst.location_label(), "App Bundle:");
        let presets = inst.location_presets();
        assert_eq!(presets.len(), 2);
        assert_eq!(
            presets[1].1,
            PathBuf::from("/Applications/DopamineBH Studio.app")
        );

        inst.rescan_prerequisites();
        let err = inst
            .launch_installed(Path::new("/nonexistent/DopamineBH Studio.app"), None)
            .unwrap_err();
        assert!(err.contains("Launcher binary not found"));

        if !PAYLOAD_EMBEDDED {
            let (tx, rx) = mpsc::channel();
            let common = CommonInstallOptions {
                install_dir: std::env::temp_dir().join("dopamine-macos-spawn-test"),
                install_deps: false,
                bootstrap_toolchain: false,
                telemetry_opt_in: false,
            };
            inst.spawn_install(common, false, tx).join().unwrap();
            assert!(rx
                .into_iter()
                .any(|e| matches!(e, InstallEvent::Done { ok: false, .. })));
        }
    }

    #[test]
    fn render_wizard_stages_and_prereq_branches_headless() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let ctx = egui::Context::default();
        apply_theme(&ctx, ACCENT);

        let all_ready = PrereqStatus {
            xcode_clt_dir: Some(PathBuf::from("/Library/Developer/CommandLineTools")),
            clang_version: Some("Apple clang 16.0".to_string()),
            rosetta_ok: true,
            brew_exe: Some(PathBuf::from("/opt/homebrew/bin/brew")),
            brew_prefix: Some(PathBuf::from("/opt/homebrew")),
            python_exe: Some(PathBuf::from("/opt/homebrew/bin/python3")),
            python_version: Some("3.12.5".to_string()),
            missing_brew_libs: Vec::new(),
            steam_game_dir: Some(PathBuf::from("/Users/alice/Steam/Brawlhalla")),
        };
        let partial_brew = PrereqStatus {
            brew_exe: Some(PathBuf::from("/opt/homebrew/bin/brew")),
            brew_prefix: Some(PathBuf::from("/opt/homebrew")),
            missing_brew_libs: vec!["libuv".to_string(), "zlib".to_string()],
            ..PrereqStatus::default()
        };
        let all_missing = PrereqStatus::default();

        for prereqs in [all_ready, partial_brew, all_missing] {
            let inst = make_installer(prereqs);
            let common = CommonInstallOptions::with_default_dir(inst.default_install_dir());
            let mut app = InstallerApp::new(inst, common);
            for stage in [
                InstallerStage::Configure,
                InstallerStage::Installing,
                InstallerStage::Finished,
            ] {
                app.stage = stage;
                app.done_ok = stage == InstallerStage::Finished;
                app.done_summary = "Installed cleanly".to_string();
                let _ = ctx.run(egui::RawInput::default(), |ctx| {
                    app.render_ui(ctx);
                });
            }
        }
    }
}
