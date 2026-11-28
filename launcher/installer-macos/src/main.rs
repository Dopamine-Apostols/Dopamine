mod bundle;
mod deps;

include!(concat!(env!("OUT_DIR"), "/payload.rs"));

use deps::{
    arch_label, default_install_dir, is_apple_silicon, launch_installed_studio,
    probe_prerequisites, run_full_install, system_applications_dir, InstallEvent, InstallOptions,
    PrereqStatus, APP_VERSION,
};
use dopamine_launcher_core::theme::{
    accent_card, apply_theme, card, pill, primary_button, secondary_button, status_dot_pill,
    BG_CANVAS, BG_TERMINAL, BORDER_SUBTLE, STATUS_ERR, STATUS_OK, STATUS_WARN, TEXT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY,
};
use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke, Vec2};
use std::collections::VecDeque;
use std::path::PathBuf;
use std::sync::mpsc::{self, Receiver};
use std::thread;
use std::time::Duration;

const ACCENT: Color32 = Color32::from_rgb(96, 165, 250);

#[derive(Debug, Clone)]
struct CliArgs {
    silent: bool,
    help: bool,
    opts: InstallOptions,
}

fn parse_cli(args: &[String]) -> Result<CliArgs, String> {
    let mut cli = CliArgs {
        silent: false,
        help: false,
        opts: InstallOptions::default(),
    };
    let mut i = 1;
    while i < args.len() {
        let arg = args[i].as_str();
        // macOS LaunchServices can pass a Process Serial Number flag when opening a .app bundle.
        if arg.starts_with("-psn_") {
            i += 1;
            continue;
        }
        match arg {
            "-h" | "--help" => cli.help = true,
            "--silent" => cli.silent = true,
            "--skip-deps" => cli.opts.install_deps = false,
            "--skip-rosetta" => cli.opts.install_rosetta = false,
            "--skip-toolchain" => cli.opts.bootstrap_toolchain = false,
            "--dir" => {
                i += 1;
                if i >= args.len() {
                    return Err("--dir requires a directory or .app bundle path".to_string());
                }
                cli.opts.install_dir = PathBuf::from(&args[i]);
            }
            other => return Err(format!("Unknown argument: {other}")),
        }
        i += 1;
    }
    Ok(cli)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Stage {
    Configure,
    Installing,
    Finished,
}

struct InstallerApp {
    stage: Stage,
    opts: InstallOptions,
    dir_buf: String,
    prereqs: PrereqStatus,
    rx: Option<Receiver<InstallEvent>>,
    progress: (u32, u32, String),
    logs: VecDeque<String>,
    done_ok: bool,
    done_summary: String,
    installed_bundle: PathBuf,
    launch_error: Option<String>,
}

impl InstallerApp {
    fn new(opts: InstallOptions) -> Self {
        let dir_buf = opts.install_dir.to_string_lossy().to_string();
        let installed_bundle = deps::resolve_app_bundle_path(&opts.install_dir);
        Self {
            stage: Stage::Configure,
            opts,
            dir_buf,
            prereqs: probe_prerequisites(),
            rx: None,
            progress: (0, 6, "Ready to install".to_string()),
            logs: VecDeque::with_capacity(800),
            done_ok: false,
            done_summary: String::new(),
            installed_bundle,
            launch_error: None,
        }
    }

    fn push_log(&mut self, line: String) {
        if self.logs.len() >= 800 {
            self.logs.pop_front();
        }
        self.logs.push_back(line);
    }

    fn start_install(&mut self) {
        let trimmed = self.dir_buf.trim();
        if trimmed.is_empty() {
            return;
        }
        self.opts.install_dir = PathBuf::from(trimmed);
        self.installed_bundle = deps::resolve_app_bundle_path(&self.opts.install_dir);
        self.logs.clear();
        self.launch_error = None;
        self.stage = Stage::Installing;
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        let opts = self.opts.clone();
        thread::spawn(move || {
            run_full_install(PAYLOAD_BYTES, opts, tx);
        });
    }

    fn poll_events(&mut self) {
        let mut events = Vec::new();
        if let Some(rx) = &self.rx {
            while let Ok(ev) = rx.try_recv() {
                events.push(ev);
            }
        }
        let mut finished = false;
        for ev in events {
            match ev {
                InstallEvent::Step {
                    current,
                    total,
                    label,
                } => {
                    self.push_log(format!("=== Step {current}/{total}: {label} ==="));
                    self.progress = (current, total, label);
                }
                InstallEvent::Log(line) => self.push_log(line),
                InstallEvent::Done {
                    ok,
                    summary,
                    app_bundle,
                    ..
                } => {
                    self.done_ok = ok;
                    self.done_summary = summary;
                    self.installed_bundle = app_bundle;
                    self.stage = Stage::Finished;
                    finished = true;
                }
            }
        }
        if finished {
            self.rx = None;
        }
    }
}

impl eframe::App for InstallerApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_events();
        if self.stage == Stage::Installing {
            ctx.request_repaint_after(Duration::from_millis(60));
        }

        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(BG_CANVAS).inner_margin(Margin::same(24)))
            .show(ctx, |ui| {
                // Header
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new("DOPAMINE")
                            .size(22.0)
                            .strong()
                            .color(TEXT_PRIMARY),
                    );
                    ui.label(RichText::new("BH").size(22.0).strong().color(ACCENT));
                    ui.add_space(6.0);
                    let arch_badge = if is_apple_silicon() {
                        format!("MACOS APPLE SILICON SETUP  v{APP_VERSION}")
                    } else {
                        format!("MACOS INTEL x64 SETUP  v{APP_VERSION}")
                    };
                    pill(ui, &arch_badge, ACCENT);
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        let (lbl, col) = if PAYLOAD_EMBEDDED {
                            ("OFFLINE PAYLOAD READY", STATUS_OK)
                        } else {
                            ("DEV PLACEHOLDER", STATUS_WARN)
                        };
                        status_dot_pill(ui, lbl, col);
                    });
                });
                ui.add_space(4.0);
                ui.label(
                    RichText::new(format!(
                        "Detected {} — installs DopamineBH Studio.app, checks Xcode CLT / Homebrew HashLink libraries / Python 3.11+, and bootstraps the portable Haxe/HashLink/Heaps/JRE/FFDec toolchain.",
                        arch_label()
                    ))
                    .size(12.5)
                    .color(TEXT_SECONDARY),
                );
                ui.add_space(14.0);

                match self.stage {
                    Stage::Configure => {
                        // System prerequisite checks
                        card(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new("Detected System Prerequisites")
                                        .size(14.0)
                                        .strong()
                                        .color(TEXT_PRIMARY),
                                );
                                ui.with_layout(
                                    egui::Layout::right_to_left(egui::Align::Center),
                                    |ui| {
                                        pill(ui, arch_label(), ACCENT);
                                    },
                                );
                            });
                            ui.add_space(8.0);

                            let xcode_ok = self.prereqs.xcode_ok();
                            let xcode_txt = match (
                                &self.prereqs.xcode_clt_dir,
                                &self.prereqs.clang_version,
                            ) {
                                (Some(d), Some(v)) => format!("{v} ({})", d.display()),
                                _ => "Not found — will launch `xcode-select --install`".to_string(),
                            };
                            status_row(ui, "Xcode CLT", &xcode_txt, xcode_ok, "INSTALL");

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
                                (None, _) => {
                                    "Homebrew not found — will install Homebrew + HashLink libs"
                                        .to_string()
                                }
                            };
                            status_row(ui, "Homebrew + Libs", &brew_txt, brew_ok, "INSTALL");

                            let py_ok = self.prereqs.python_exe.is_some();
                            let py_txt = match (
                                &self.prereqs.python_version,
                                &self.prereqs.python_exe,
                            ) {
                                (Some(v), Some(p)) => format!("Python {v} ({})", p.display()),
                                _ => "Not found — will install `python@3.12` via Homebrew"
                                    .to_string(),
                            };
                            status_row(ui, "Python 3.11+", &py_txt, py_ok, "INSTALL");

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
                                    self.prereqs.rosetta_ok,
                                    "OPTIONAL",
                                );
                            }

                            let bh_ok = self.prereqs.steam_game_dir.is_some();
                            let bh_txt = match &self.prereqs.steam_game_dir {
                                Some(p) => format!("Found at {}", p.display()),
                                None => {
                                    "Not detected yet (install Brawlhalla via Steam to build)"
                                        .to_string()
                                }
                            };
                            status_row(ui, "Steam Brawlhalla", &bh_txt, bh_ok, "INFO");
                        });

                        ui.add_space(12.0);

                        // Install destination & options
                        card(ui, |ui| {
                            ui.label(
                                RichText::new("Installation Destination & Components")
                                    .size(14.0)
                                    .strong()
                                    .color(TEXT_PRIMARY),
                            );
                            ui.add_space(8.0);
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new("App Bundle:")
                                        .size(12.5)
                                        .color(TEXT_SECONDARY),
                                );
                                ui.add(
                                    egui::TextEdit::singleline(&mut self.dir_buf)
                                        .desired_width(ui.available_width() - 215.0),
                                );
                                if secondary_button(
                                    ui,
                                    "~/Applications",
                                    Vec2::new(108.0, 28.0),
                                    true,
                                )
                                .clicked()
                                {
                                    self.dir_buf =
                                        default_install_dir().to_string_lossy().to_string();
                                }
                                if secondary_button(
                                    ui,
                                    "/Applications",
                                    Vec2::new(98.0, 28.0),
                                    true,
                                )
                                .clicked()
                                {
                                    self.dir_buf =
                                        system_applications_dir().to_string_lossy().to_string();
                                }
                            });
                            ui.add_space(10.0);
                            ui.checkbox(
                                &mut self.opts.install_deps,
                                "Install missing Homebrew dependencies (Python 3.12, sdl2-compat, libpng, jpeg-turbo, libuv, zlib)",
                            );
                            if is_apple_silicon() {
                                ui.checkbox(
                                    &mut self.opts.install_rosetta,
                                    "Install Rosetta 2 for out-of-process x86_64 Wwise audio helper (Apple Silicon)",
                                );
                            }
                            ui.checkbox(
                                &mut self.opts.bootstrap_toolchain,
                                "Bootstrap portable toolchain now (Haxe 4.3.7, HashLink 1.15, Heaps 2.1.0, JRE 21, FFDec)",
                            );
                        });

                        ui.add_space(14.0);
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            let can_install = PAYLOAD_EMBEDDED && !self.dir_buf.trim().is_empty();
                            if primary_button(
                                ui,
                                "Install DopamineBH Studio",
                                ACCENT,
                                Vec2::new(210.0, 36.0),
                                can_install,
                            )
                            .clicked()
                            {
                                self.start_install();
                            }
                            if secondary_button(ui, "Re-scan", Vec2::new(92.0, 36.0), true)
                                .clicked()
                            {
                                self.prereqs = probe_prerequisites();
                            }
                            if secondary_button(ui, "Cancel", Vec2::new(88.0, 36.0), true)
                                .clicked()
                            {
                                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                            }
                        });
                    }

                    Stage::Installing => {
                        let (cur, tot, ref lbl) = self.progress;
                        let frac = if tot > 0 {
                            (cur as f32 / tot as f32).clamp(0.0, 1.0)
                        } else {
                            0.0
                        };
                        accent_card(ui, ACCENT, |ui| {
                            ui.horizontal(|ui| {
                                ui.spinner();
                                ui.label(
                                    RichText::new(format!("Step {cur}/{tot}: {lbl}"))
                                        .size(14.0)
                                        .strong()
                                        .color(TEXT_PRIMARY),
                                );
                            });
                            ui.add_space(8.0);
                            ui.add(
                                egui::ProgressBar::new(frac)
                                    .fill(ACCENT)
                                    .desired_height(10.0)
                                    .show_percentage(),
                            );
                        });
                        ui.add_space(12.0);
                        render_log_box(ui, &self.logs, 350.0);
                    }

                    Stage::Finished => {
                        let col = if self.done_ok { STATUS_OK } else { STATUS_ERR };
                        accent_card(ui, col, |ui| {
                            ui.horizontal(|ui| {
                                status_dot_pill(
                                    ui,
                                    if self.done_ok {
                                        "INSTALLATION COMPLETE"
                                    } else {
                                        "INSTALLATION FAILED"
                                    },
                                    col,
                                );
                            });
                            ui.add_space(8.0);
                            ui.label(
                                RichText::new(&self.done_summary)
                                    .size(13.5)
                                    .color(TEXT_PRIMARY),
                            );
                            if let Some(err) = &self.launch_error {
                                ui.add_space(6.0);
                                ui.label(RichText::new(err).size(12.0).color(STATUS_ERR));
                            }
                        });

                        ui.add_space(12.0);
                        render_log_box(ui, &self.logs, 270.0);
                        ui.add_space(14.0);

                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if self.done_ok
                                && primary_button(
                                    ui,
                                    "Launch DopamineBH Studio",
                                    ACCENT,
                                    Vec2::new(210.0, 36.0),
                                    true,
                                )
                                .clicked()
                            {
                                match launch_installed_studio(&self.installed_bundle) {
                                    Ok(()) => {
                                        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                                    }
                                    Err(e) => self.launch_error = Some(e),
                                }
                            }
                            if !self.done_ok
                                && secondary_button(ui, "Back", Vec2::new(88.0, 36.0), true)
                                    .clicked()
                            {
                                self.stage = Stage::Configure;
                            }
                            if secondary_button(ui, "Close", Vec2::new(88.0, 36.0), true).clicked()
                            {
                                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                            }
                        });
                    }
                }
            });
    }
}

fn status_row(ui: &mut egui::Ui, label: &str, detail: &str, ok: bool, missing_badge: &str) {
    ui.horizontal(|ui| {
        let col = if ok { STATUS_OK } else { STATUS_WARN };
        status_dot_pill(ui, if ok { "OK" } else { missing_badge }, col);
        ui.add_space(4.0);
        ui.label(RichText::new(label).size(12.5).strong().color(TEXT_PRIMARY));
        ui.label(RichText::new("—").size(12.5).color(TEXT_MUTED));
        ui.label(RichText::new(detail).size(12.0).color(TEXT_SECONDARY));
    });
    ui.add_space(4.0);
}

fn render_log_box(ui: &mut egui::Ui, logs: &VecDeque<String>, height: f32) {
    egui::Frame::new()
        .fill(BG_TERMINAL)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::same(12))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            egui::ScrollArea::vertical()
                .max_height(height)
                .stick_to_bottom(true)
                .show(ui, |ui| {
                    for line in logs {
                        ui.label(
                            RichText::new(line)
                                .size(11.5)
                                .monospace()
                                .color(TEXT_SECONDARY),
                        );
                    }
                });
        });
}

fn run_silent(opts: InstallOptions) -> i32 {
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        run_full_install(PAYLOAD_BYTES, opts, tx);
    });
    let mut exit_code = 1;
    for ev in rx {
        match ev {
            InstallEvent::Step {
                current,
                total,
                label,
            } => println!("step {current}/{total}: {label}"),
            InstallEvent::Log(line) => println!("{line}"),
            InstallEvent::Done { ok, summary, .. } => {
                println!("{summary}");
                exit_code = if ok { 0 } else { 1 };
            }
        }
    }
    exit_code
}

fn main() -> eframe::Result<()> {
    let raw_args: Vec<String> = std::env::args().collect();
    let cli = match parse_cli(&raw_args) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("Error: {e}");
            std::process::exit(2);
        }
    };
    if cli.help {
        println!(
            "DopamineBH Studio macOS Installer v{APP_VERSION}\n\
             Usage: DopamineBH-Setup-macos [options]\n\
               --silent          Run headlessly without opening GUI\n\
               --dir <path>      Install destination .app or folder (default: ~/Applications/DopamineBH Studio.app)\n\
               --skip-deps       Skip checking/installing Xcode CLT, Homebrew, libs & Python\n\
               --skip-rosetta    Skip checking/installing Rosetta 2 on Apple Silicon\n\
               --skip-toolchain  Skip running `dopamine.py setup`\n\
               -h, --help        Show this help message"
        );
        return Ok(());
    }
    if cli.silent {
        std::process::exit(run_silent(cli.opts));
    }

    let native_options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title(format!("DopamineBH Studio Setup v{APP_VERSION}"))
            .with_inner_size(Vec2::new(780.0, 650.0))
            .with_min_inner_size(Vec2::new(680.0, 560.0)),
        ..Default::default()
    };

    let opts = cli.opts;
    eframe::run_native(
        "DopamineBH Studio Setup",
        native_options,
        Box::new(move |cc| {
            apply_theme(&cc.egui_ctx, ACCENT);
            Ok(Box::new(InstallerApp::new(opts)))
        }),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_silent_cli_flags_and_ignores_macos_psn() {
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
        let cli = parse_cli(&args).expect("parse");
        assert!(cli.silent);
        assert!(!cli.help);
        assert_eq!(
            cli.opts.install_dir,
            PathBuf::from("/tmp/DopamineBH Studio.app")
        );
        assert!(!cli.opts.install_deps);
        assert!(!cli.opts.install_rosetta);
        assert!(!cli.opts.bootstrap_toolchain);
    }

    #[test]
    fn parses_help_and_rejects_bad_flags() {
        let help = parse_cli(&["bin".into(), "--help".into()]).expect("help");
        assert!(help.help);
        assert!(parse_cli(&["bin".into(), "--dir".into()]).is_err());
        assert!(parse_cli(&["bin".into(), "--bogus".into()]).is_err());
    }
}
