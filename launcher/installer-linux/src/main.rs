mod deps;

include!(concat!(env!("OUT_DIR"), "/payload.rs"));

use deps::{
    default_install_dir, distro_install_command, launch_installed_studio, probe_prerequisites,
    run_full_install, InstallOptions, LinuxDistro, PrereqStatus, APP_VERSION,
};
use dopamine_launcher_core::installer::{
    run_installer, status_row, CommonInstallOptions, ExtraFlagResult, InstallEvent,
    PlatformInstaller,
};
use dopamine_launcher_core::theme::{secondary_button, STATUS_OK, STATUS_WARN, TEXT_MUTED};
use eframe::egui::{self, Color32, RichText, Vec2};
use std::path::{Path, PathBuf};
use std::sync::mpsc::Sender;
use std::thread;

const ACCENT: Color32 = Color32::from_rgb(56, 189, 248);

struct LinuxInstaller {
    with_wine: bool,
    create_app_menu: bool,
    create_desktop_shortcut: bool,
    prereqs: PrereqStatus,
}

impl LinuxInstaller {
    fn new() -> Self {
        Self {
            with_wine: true,
            create_app_menu: true,
            create_desktop_shortcut: true,
            prereqs: probe_prerequisites(),
        }
    }
}

impl PlatformInstaller for LinuxInstaller {
    fn window_title(&self) -> String {
        "DopamineBH Studio Setup — Linux".to_string()
    }

    fn window_size(&self) -> Vec2 {
        Vec2::new(740.0, 680.0)
    }

    fn min_window_size(&self) -> Vec2 {
        Vec2::new(640.0, 560.0)
    }

    fn accent_color(&self) -> Color32 {
        ACCENT
    }

    fn header_badge(&self) -> String {
        format!(
            "LINUX {} SETUP  v{APP_VERSION}",
            std::env::consts::ARCH.to_uppercase()
        )
    }

    fn subtitle(&self) -> String {
        "Self-contained native Linux installer — OpenGL 4.6 + Wine64 Wwise audio".to_string()
    }

    fn payload_embedded(&self) -> bool {
        PAYLOAD_EMBEDDED
    }

    fn dev_placeholder_warning(&self) -> Option<String> {
        Some(
            "Development build: no embedded payload. Run `python3 dopamine.py installer` to package dist/DopamineBH-Setup-linux-x86_64."
                .to_string(),
        )
    }

    fn default_install_dir(&self) -> PathBuf {
        default_install_dir()
    }

    fn parse_extra_flag(&mut self, arg: &str) -> Option<Result<ExtraFlagResult, String>> {
        match arg {
            "-s" => Some(Ok(ExtraFlagResult::Silent)),
            "--with-wine" => {
                self.with_wine = true;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-wine" => {
                self.with_wine = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-shortcuts" => {
                self.create_app_menu = false;
                self.create_desktop_shortcut = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-desktop" => {
                self.create_desktop_shortcut = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            "--no-app-menu" => {
                self.create_app_menu = false;
                Some(Ok(ExtraFlagResult::Handled))
            }
            _ => None,
        }
    }

    fn help_text(&self) -> String {
        format!(
            "DopamineBH Studio Linux Setup v{APP_VERSION}\n\
             Usage: DopamineBH-Setup-linux-x86_64 [OPTIONS]\n\
               --silent, -s        Run headless installation without GUI\n\
               --dir <path>        Override install directory (default: $XDG_DATA_HOME/DopamineBH)\n\
               --skip-deps         Skip system package installation (pacman/apt-get/dnf/brew)\n\
               --with-wine         Include Wine packages for Wwise game audio (default)\n\
               --no-wine           Skip optional Wine packages\n\
               --skip-toolchain    Skip `dopamine.py setup` portable toolchain bootstrap\n\
               --no-shortcuts      Skip Application Menu entry, ~/.local/bin symlink, and Desktop shortcut\n\
               --no-desktop        Skip Desktop shortcut only\n\
               --no-app-menu       Skip Application Menu entry and ~/.local/bin symlink\n\
               --telemetry-opt-in  Opt in to anonymous post-session performance telemetry (default: off)\n\
               --no-telemetry      Explicitly disable anonymous performance telemetry (default)\n\
               -h, --help          Show this help message"
        )
    }

    fn print_help_on_cli_error(&self) -> bool {
        true
    }

    fn rescan_prerequisites(&mut self) {
        self.prereqs = probe_prerequisites();
    }

    fn render_prerequisites(&self, ui: &mut egui::Ui) {
        let distro = self.prereqs.resolved_distro();
        let distro_color = if distro == LinuxDistro::Unknown {
            STATUS_WARN
        } else {
            STATUS_OK
        };
        let distro_badge = distro.pkg_manager().unwrap_or("MANUAL");
        status_row(
            ui,
            "Linux Distribution",
            &self.prereqs.distro_name,
            distro_badge,
            distro_color,
        );

        let (py_text, py_badge, py_col) = match &self.prereqs.python {
            Some((p, ver)) => (
                format!("Python {ver} ({})", p.display()),
                "READY",
                STATUS_OK,
            ),
            None => (
                "Will be installed via system package manager".to_string(),
                "MISSING",
                STATUS_WARN,
            ),
        };
        status_row(ui, "Python 3.11+", &py_text, py_badge, py_col);

        let (dev_text, dev_badge, dev_col) = if self.prereqs.compiler.is_some()
            && self.prereqs.pkg_config.is_some()
            && self.prereqs.missing_dev_libs.is_empty()
        {
            let cc = self
                .prereqs
                .compiler
                .as_ref()
                .map(|p| p.display().to_string())
                .unwrap_or_default();
            (
                format!("{cc} + SDL2, OpenGL, libpng, libturbojpeg, libuv, zlib"),
                "READY",
                STATUS_OK,
            )
        } else {
            let mut parts = Vec::new();
            if self.prereqs.compiler.is_none() {
                parts.push("clang/gcc".to_string());
            }
            if self.prereqs.pkg_config.is_none() {
                parts.push("pkg-config".to_string());
            }
            parts.extend(self.prereqs.missing_dev_libs.clone());
            (
                format!("Missing: {}", parts.join(", ")),
                "MISSING",
                STATUS_WARN,
            )
        };
        status_row(ui, "C/C++ & Dev Libraries", &dev_text, dev_badge, dev_col);

        let (wine_text, wine_badge, wine_col) = if self.prereqs.wine_ready {
            (
                "Wine / Proton Wwise audio bridge ready (PipeWire / PulseAudio)".to_string(),
                "READY",
                STATUS_OK,
            )
        } else {
            (
                format!(
                    "Optional for Wwise game audio (missing: {})",
                    self.prereqs.wine_missing.join(", ")
                ),
                "OPTIONAL",
                TEXT_MUTED,
            )
        };
        status_row(ui, "Wine64 Wwise Audio", &wine_text, wine_badge, wine_col);

        let (gm_text, gm_badge, gm_col) = match &self.prereqs.gamemode {
            Some(p) => (p.display().to_string(), "INSTALLED", STATUS_OK),
            None => (
                "Optional CPU governor boost (gamemoderun)".to_string(),
                "OPTIONAL",
                TEXT_MUTED,
            ),
        };
        status_row(ui, "Feral GameMode", &gm_text, gm_badge, gm_col);

        let (steam_text, steam_badge, steam_col) = match &self.prereqs.steam_brawlhalla {
            Some(p) => (p.display().to_string(), "FOUND", STATUS_OK),
            None => (
                "Not detected yet — install Brawlhalla via Steam before building".to_string(),
                "NOT FOUND",
                STATUS_WARN,
            ),
        };
        status_row(ui, "Steam Brawlhalla", &steam_text, steam_badge, steam_col);
    }

    fn location_hint(&self) -> Option<&'static str> {
        Some("User-writable directory (defaults to $XDG_DATA_HOME/DopamineBH or ~/.local/share/DopamineBH).")
    }

    fn render_options(&mut self, ui: &mut egui::Ui, common: &mut CommonInstallOptions) {
        let distro = self.prereqs.resolved_distro();
        let pkg_mgr_label = if !distro.needs_elevation() {
            "Install missing packages via brew (user-local, no admin or reboot)".to_string()
        } else {
            distro
                .pkg_manager()
                .map(|m| format!("Install missing system packages via {m} (prompts with pkexec)"))
                .unwrap_or_else(|| {
                    "Install missing system packages (unsupported distro — manual install needed)"
                        .to_string()
                })
        };
        ui.checkbox(&mut common.install_deps, pkg_mgr_label);
        let wine_label = if distro == LinuxDistro::FedoraAtomic {
            "Include MinGW-w64 (builds Wwise audio helper for Steam Proton / Wine)"
        } else {
            "Include Wine (wine / winegcc / winebuild) for native Wwise game audio"
        };
        ui.add_enabled(
            common.install_deps,
            egui::Checkbox::new(&mut self.with_wine, wine_label),
        );
        ui.checkbox(
            &mut common.bootstrap_toolchain,
            "Bootstrap portable Haxe / HashLink / Heaps / JRE / FFDec now (dopamine.py setup)",
        );
        ui.checkbox(
            &mut self.create_app_menu,
            "Create Application Menu entry (~/.local/share/applications) & ~/.local/bin/dopamine-studio",
        );
        ui.checkbox(
            &mut self.create_desktop_shortcut,
            "Create Desktop shortcut (~/Desktop/DopamineBH Studio.desktop)",
        );
    }

    fn render_finished_extra(
        &self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        done_ok: bool,
        install_target: &Path,
        fallback_cmd: Option<&str>,
    ) {
        if done_ok {
            ui.label(
                RichText::new(format!(
                    "Uninstall anytime via {}/uninstall-dopaminebh.sh (never modifies Steam Brawlhalla).",
                    install_target.display()
                ))
                .size(11.5)
                .color(TEXT_MUTED),
            );
        }
        if let Some(cmd) = fallback_cmd {
            ui.add_space(6.0);
            ui.horizontal(|ui| {
                ui.label(RichText::new(cmd).monospace().size(11.5).color(STATUS_WARN));
                if secondary_button(ui, "Copy command", Vec2::new(115.0, 26.0), true).clicked() {
                    ctx.copy_text(cmd.to_string());
                }
            });
        } else if !done_ok {
            if let Some((_, _, human)) =
                distro_install_command(self.prereqs.resolved_distro(), self.with_wine)
            {
                ui.add_space(4.0);
                ui.label(
                    RichText::new(format!("Manual package install: {human}"))
                        .monospace()
                        .size(11.0)
                        .color(TEXT_MUTED),
                );
            }
        }
    }

    fn spawn_install(
        &self,
        common: CommonInstallOptions,
        gui_mode: bool,
        tx: Sender<InstallEvent>,
    ) -> thread::JoinHandle<()> {
        let opts = InstallOptions {
            common,
            with_wine: self.with_wine,
            create_app_menu: self.create_app_menu,
            create_desktop_shortcut: self.create_desktop_shortcut,
        };
        thread::spawn(move || {
            run_full_install(PAYLOAD_BYTES, opts, gui_mode, tx);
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

fn main() {
    if let Err(e) = run_installer(LinuxInstaller::new()) {
        eprintln!("Failed to open Setup UI: {e}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use dopamine_launcher_core::installer::{parse_cli_args, InstallerApp, InstallerStage};
    use dopamine_launcher_core::theme::apply_theme;

    #[test]
    fn parse_cli_flags_and_errors() {
        let args: Vec<String> = [
            "DopamineBH-Setup-linux-x86_64",
            "--silent",
            "--dir",
            "/tmp/dbh-test",
            "--skip-deps",
            "--no-wine",
            "--skip-toolchain",
            "--no-shortcuts",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect();
        let mut inst = LinuxInstaller::new();
        let parsed = parse_cli_args(&mut inst, &args).expect("parse ok");
        assert!(parsed.silent);
        assert!(!parsed.help);
        assert_eq!(parsed.common.install_dir, PathBuf::from("/tmp/dbh-test"));
        assert!(!parsed.common.install_deps);
        assert!(!inst.with_wine);
        assert!(!parsed.common.bootstrap_toolchain);
        assert!(!parsed.common.telemetry_opt_in);
        assert!(!inst.create_app_menu);
        assert!(!inst.create_desktop_shortcut);

        let wine_on: Vec<String> = [
            "setup",
            "--no-wine",
            "--with-wine",
            "--no-desktop",
            "--telemetry-opt-in",
        ]
            .iter()
            .map(|s| s.to_string())
            .collect();
        let mut inst2 = LinuxInstaller::new();
        let parsed2 = parse_cli_args(&mut inst2, &wine_on).expect("parse ok");
        assert!(inst2.with_wine);
        assert!(inst2.create_app_menu);
        assert!(!inst2.create_desktop_shortcut);
        assert!(parsed2.common.telemetry_opt_in);
        assert!(inst2.help_text().contains("--telemetry-opt-in"));

        let missing_dir: Vec<String> = ["setup", "--dir"].iter().map(|s| s.to_string()).collect();
        assert!(parse_cli_args(&mut LinuxInstaller::new(), &missing_dir).is_err());

        let unknown: Vec<String> = ["setup", "--bogus"].iter().map(|s| s.to_string()).collect();
        assert!(parse_cli_args(&mut LinuxInstaller::new(), &unknown).is_err());
    }

    #[test]
    fn render_wizard_stages_headless() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, ACCENT);
        let inst = LinuxInstaller::new();
        let common = CommonInstallOptions::with_default_dir(inst.default_install_dir());
        let mut app = InstallerApp::new(inst, common);
        app.push_log("$ pacman -S --needed --noconfirm sdl2".to_string());
        app.push_log("Warning: optional Wine skipped".to_string());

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
