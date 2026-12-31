#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod deps;

include!(concat!(env!("OUT_DIR"), "/payload.rs"));

use deps::{
    clang64_bin_dir, default_install_dir, launch_installed_studio, probe_prerequisites,
    run_full_install, InstallOptions, PrereqStatus, APP_VERSION,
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

const ACCENT: Color32 = Color32::from_rgb(129, 140, 248);

#[cfg(windows)]
fn attach_parent_console_if_cli() {
    extern "system" {
        fn AttachConsole(dwProcessId: u32) -> i32;
        fn GetStdHandle(nStdHandle: u32) -> isize;
    }
    const ATTACH_PARENT_PROCESS: u32 = u32::MAX;
    const STD_OUTPUT_HANDLE: u32 = (-11i32) as u32;
    unsafe {
        // Only attach to parent console when stdout is not already redirected to a pipe/file.
        let h = GetStdHandle(STD_OUTPUT_HANDLE);
        if h == 0 || h == -1 {
            let _ = AttachConsole(ATTACH_PARENT_PROCESS);
        }
    }
}

#[cfg(not(windows))]
fn attach_parent_console_if_cli() {}

struct WindowsInstaller {
    create_start_menu: bool,
    create_desktop_shortcut: bool,
    register_uninstaller: bool,
    prereqs: PrereqStatus,
}

impl WindowsInstaller {
    fn new() -> Self {
        Self {
            create_start_menu: true,
            create_desktop_shortcut: true,
            register_uninstaller: true,
            prereqs: probe_prerequisites(),
        }
    }
}

impl PlatformInstaller for WindowsInstaller {
    fn window_title(&self) -> String {
        format!("DopamineBH Studio Setup v{APP_VERSION}")
    }

    fn window_size(&self) -> Vec2 {
        Vec2::new(760.0, 620.0)
    }

    fn min_window_size(&self) -> Vec2 {
        Vec2::new(660.0, 540.0)
    }

    fn accent_color(&self) -> Color32 {
        ACCENT
    }

    fn header_badge(&self) -> String {
        format!("WINDOWS x64 SETUP  v{APP_VERSION}")
    }

    fn subtitle(&self) -> String {
        "Installs DopamineBH Studio, Python 3.12, MSYS2 CLANG64 LLVM & static libraries, and the portable Haxe/HashLink/Heaps/JRE/FFDec toolchain — no administrator privileges required.".to_string()
    }

    fn payload_embedded(&self) -> bool {
        PAYLOAD_EMBEDDED
    }

    fn default_install_dir(&self) -> PathBuf {
        default_install_dir()
    }

    fn parse_extra_flag(&mut self, arg: &str) -> Option<Result<ExtraFlagResult, String>> {
        match arg {
            "/?" => Some(Ok(ExtraFlagResult::Help)),
            "/S" | "/silent" => Some(Ok(ExtraFlagResult::Silent)),
            "--no-shortcuts" => {
                self.create_start_menu = false;
                self.create_desktop_shortcut = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-desktop" => {
                self.create_desktop_shortcut = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-start-menu" => {
                self.create_start_menu = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-uninstall-entry" => {
                self.register_uninstaller = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            _ => None,
        }
    }

    fn help_text(&self) -> String {
        format!(
            "DopamineBH Studio Windows Installer v{APP_VERSION}\n\
             Usage: DopamineBH-Setup-x64.exe [options]\n\
               --silent              Run headlessly without opening GUI\n\
               --dir <path>          Install destination (default: %LOCALAPPDATA%\\DopamineBH)\n\
               --skip-deps           Skip installing Python 3.12 / MSYS2 CLANG64\n\
               --skip-toolchain      Skip running `dopamine.py setup`\n\
               --no-shortcuts        Skip creating Start Menu and Desktop shortcuts\n\
               --no-desktop          Skip creating Desktop shortcut\n\
               --no-start-menu       Skip creating Start Menu shortcut\n\
               --no-uninstall-entry  Skip Windows Installed Apps registry entry\n\
               --telemetry-opt-in    Enable anonymous post-session performance telemetry (default: on)\n\
               --no-telemetry        Disable anonymous performance telemetry"
        )
    }

    fn rescan_prerequisites(&mut self) {
        self.prereqs = probe_prerequisites();
    }

    fn render_prerequisites(&self, ui: &mut egui::Ui) {
        let py_ok = self.prereqs.python_exe.is_some();
        let py_txt = match (&self.prereqs.python_version, &self.prereqs.python_exe) {
            (Some(v), Some(p)) => format!("Python {v} ({})", p.display()),
            _ => "Not found — will auto-install Python 3.12 (user scope)".to_string(),
        };
        status_row(
            ui,
            "Python 3.11+",
            &py_txt,
            if py_ok { "OK" } else { "INSTALL" },
            if py_ok { STATUS_OK } else { STATUS_WARN },
        );

        let msys_txt = match (
            self.prereqs.static_libs_ok,
            &self.prereqs.clang_exe,
            &self.prereqs.msys2_bash,
        ) {
            (true, Some(clang), _) => format!("Ready ({} + static libs)", clang.display()),
            (true, None, _) => format!("Installed at {}", clang64_bin_dir().display()),
            (false, _, Some(_)) => {
                "MSYS2 found — will install CLANG64 compiler & static libs".to_string()
            }
            (false, _, None) => {
                "Not found — will auto-install MSYS2 + CLANG64 toolchain".to_string()
            }
        };
        status_row(
            ui,
            "MSYS2 CLANG64",
            &msys_txt,
            if self.prereqs.static_libs_ok {
                "OK"
            } else {
                "INSTALL"
            },
            if self.prereqs.static_libs_ok {
                STATUS_OK
            } else {
                STATUS_WARN
            },
        );

        let bh_ok = self.prereqs.steam_game_dir.is_some();
        let bh_txt = match &self.prereqs.steam_game_dir {
            Some(p) => format!("Found at {}", p.display()),
            None => "Not detected yet (install Brawlhalla via Steam to build)".to_string(),
        };
        status_row(
            ui,
            "Steam Brawlhalla",
            &bh_txt,
            if bh_ok { "OK" } else { "INSTALL" },
            if bh_ok { STATUS_OK } else { STATUS_WARN },
        );
    }

    fn render_options(&mut self, ui: &mut egui::Ui, common: &mut CommonInstallOptions) {
        ui.checkbox(
            &mut common.install_deps,
            "Install missing Windows build dependencies (Python 3.12 + MSYS2 CLANG64)",
        );
        ui.checkbox(
            &mut common.bootstrap_toolchain,
            "Bootstrap portable toolchain now (Haxe 4.3.7, HashLink 1.15, Heaps 2.1.0, JRE 21, FFDec)",
        );
        ui.checkbox(&mut self.create_start_menu, "Create Start Menu shortcut");
        ui.checkbox(&mut self.create_desktop_shortcut, "Create Desktop shortcut");
        ui.checkbox(
            &mut self.register_uninstaller,
            "Register in Windows Installed Apps (per-user uninstaller)",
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
            create_start_menu: self.create_start_menu,
            create_desktop_shortcut: self.create_desktop_shortcut,
            register_uninstaller: self.register_uninstaller,
        };
        thread::spawn(move || {
            run_full_install(PAYLOAD_BYTES, opts, tx);
        })
    }

    fn launch_installed(
        &self,
        install_target: &Path,
        python_exe: Option<&Path>,
    ) -> Result<(), String> {
        launch_installed_studio(install_target, python_exe)
    }
}

fn main() -> eframe::Result<()> {
    if std::env::args_os().len() > 1 {
        attach_parent_console_if_cli();
    }
    run_installer(WindowsInstaller::new())
}

#[cfg(test)]
mod tests {
    use super::*;
    use dopamine_launcher_core::installer::{parse_cli_args, InstallerApp, InstallerStage};
    use dopamine_launcher_core::theme::apply_theme;
    use std::sync::mpsc;

    fn make_installer(prereqs: PrereqStatus) -> WindowsInstaller {
        WindowsInstaller {
            create_start_menu: true,
            create_desktop_shortcut: true,
            register_uninstaller: true,
            prereqs,
        }
    }

    #[test]
    fn parses_silent_and_windows_style_cli_flags() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let args: Vec<String> = [
            "DopamineBH-Setup-x64.exe",
            "--silent",
            "--dir",
            r"C:\Temp\DopamineTest",
            "--skip-deps",
            "--skip-toolchain",
            "--no-shortcuts",
            "--no-uninstall-entry",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect();
        let mut inst = WindowsInstaller::new();
        let cli = parse_cli_args(&mut inst, &args).expect("parse");
        assert!(cli.silent);
        assert_eq!(
            cli.common.install_dir,
            PathBuf::from(r"C:\Temp\DopamineTest")
        );
        assert!(!cli.common.install_deps);
        assert!(!cli.common.bootstrap_toolchain);
        assert!(cli.common.telemetry_opt_in);
        assert!(!inst.create_start_menu);
        assert!(!inst.create_desktop_shortcut);
        assert!(!inst.register_uninstaller);

        let opt_out = parse_cli_args(
            &mut inst,
            &["bin".into(), "/S".into(), "--no-telemetry".into()],
        )
        .expect("opt-out");
        assert!(opt_out.silent);
        assert!(!opt_out.common.telemetry_opt_in);
        assert!(inst.help_text().contains("--no-telemetry"));

        let mut inst2 = make_installer(PrereqStatus::default());
        let slash_silent = parse_cli_args(
            &mut inst2,
            &[
                "bin".into(),
                "/silent".into(),
                "--no-desktop".into(),
                "--no-start-menu".into(),
            ],
        )
        .expect("slash silent");
        assert!(slash_silent.silent);
        assert!(!inst2.create_desktop_shortcut);
        assert!(!inst2.create_start_menu);
        assert!(inst2.register_uninstaller);

        let slash_help = parse_cli_args(&mut inst2, &["bin".into(), "/?".into()]).expect("help");
        assert!(slash_help.help);

        assert!(parse_cli_args(&mut inst2, &["bin".into(), "--dir".into()]).is_err());
        assert!(parse_cli_args(&mut inst2, &["bin".into(), "--bogus".into()]).is_err());
    }

    #[test]
    fn metadata_console_stub_and_launch_error_paths() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        #[cfg(not(windows))]
        attach_parent_console_if_cli();

        let mut inst = make_installer(PrereqStatus::default());
        assert!(inst.window_title().contains("DopamineBH Studio Setup"));
        assert_eq!(inst.window_size(), Vec2::new(760.0, 620.0));
        assert_eq!(inst.min_window_size(), Vec2::new(660.0, 540.0));
        assert_eq!(inst.accent_color(), ACCENT);
        assert!(inst.header_badge().contains("WINDOWS x64 SETUP"));
        assert!(inst.subtitle().contains("MSYS2 CLANG64"));
        assert_eq!(inst.payload_embedded(), PAYLOAD_EMBEDDED);

        inst.rescan_prerequisites();
        let err = inst
            .launch_installed(Path::new("/nonexistent/dopamine-win-dir"), None)
            .unwrap_err();
        assert!(err.contains("Launcher not found at"));

        if !PAYLOAD_EMBEDDED {
            let (tx, rx) = mpsc::channel();
            let common = CommonInstallOptions {
                install_dir: std::env::temp_dir().join("dopamine-win-spawn-test"),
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
    fn render_wizard_stages_and_all_msys2_prereq_branches_headless() {
        let _lock = deps::ENV_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let ctx = egui::Context::default();
        apply_theme(&ctx, ACCENT);

        let states = [
            PrereqStatus {
                python_exe: Some(PathBuf::from(r"C:\Python312\python.exe")),
                python_version: Some("3.12.10".to_string()),
                msys2_bash: Some(PathBuf::from(r"C:\msys64\usr\bin\bash.exe")),
                clang_exe: Some(PathBuf::from(r"C:\msys64\clang64\bin\clang.exe")),
                static_libs_ok: true,
                steam_game_dir: Some(PathBuf::from(r"C:\Steam\steamapps\common\Brawlhalla")),
            },
            PrereqStatus {
                static_libs_ok: true,
                clang_exe: None,
                ..PrereqStatus::default()
            },
            PrereqStatus {
                static_libs_ok: false,
                msys2_bash: Some(PathBuf::from(r"C:\msys64\usr\bin\bash.exe")),
                ..PrereqStatus::default()
            },
            PrereqStatus::default(),
        ];

        for prereqs in states {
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
