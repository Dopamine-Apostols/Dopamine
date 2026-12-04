mod bundle;
mod deps;

include!(concat!(env!("OUT_DIR"), "/payload.rs"));

use deps::{
    distro_install_command, launch_installed_studio, probe_prerequisites, run_full_install,
    InstallEvent, InstallOptions, LinuxDistro, PrereqStatus, APP_VERSION,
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

const ACCENT: Color32 = Color32::from_rgb(56, 189, 248);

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
        match args[i].as_str() {
            "-h" | "--help" => cli.help = true,
            "--silent" | "-s" => cli.silent = true,
            "--skip-deps" => cli.opts.install_deps = false,
            "--with-wine" => cli.opts.with_wine = true,
            "--no-wine" => cli.opts.with_wine = false,
            "--skip-toolchain" => cli.opts.bootstrap_toolchain = false,
            "--no-shortcuts" => {
                cli.opts.create_app_menu = false;
                cli.opts.create_desktop_shortcut = false;
            }
            "--no-desktop" => cli.opts.create_desktop_shortcut = false,
            "--no-app-menu" => cli.opts.create_app_menu = false,
            "--dir" => {
                i += 1;
                if i >= args.len() {
                    return Err("--dir requires a directory path".to_string());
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
    installed_dir: PathBuf,
    installed_python: Option<PathBuf>,
    fallback_cmd: Option<String>,
    launch_error: Option<String>,
}

impl InstallerApp {
    fn new(opts: InstallOptions) -> Self {
        let dir_buf = opts.install_dir.to_string_lossy().to_string();
        let installed_dir = opts.install_dir.clone();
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
            installed_dir,
            installed_python: None,
            fallback_cmd: None,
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
        self.installed_dir = self.opts.install_dir.clone();
        self.logs.clear();
        self.fallback_cmd = None;
        self.launch_error = None;
        self.stage = Stage::Installing;
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        let opts = self.opts.clone();
        thread::spawn(move || {
            run_full_install(PAYLOAD_BYTES, opts, true, tx);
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
                    self.progress = (current, total, label);
                }
                InstallEvent::Log(line) => self.push_log(line),
                InstallEvent::Finished {
                    ok,
                    summary,
                    install_dir,
                    python_exe,
                    fallback_cmd,
                } => {
                    self.done_ok = ok;
                    self.done_summary = summary;
                    self.installed_dir = install_dir;
                    self.installed_python = python_exe;
                    self.fallback_cmd = fallback_cmd;
                    self.stage = Stage::Finished;
                    finished = true;
                }
            }
        }
        if finished {
            self.rx = None;
            self.prereqs = probe_prerequisites();
        }
    }

    fn render_header(&self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new("DopamineBH Studio Setup")
                            .size(21.0)
                            .strong()
                            .color(TEXT_PRIMARY),
                    );
                    pill(
                        ui,
                        &format!("LINUX {}", std::env::consts::ARCH.to_uppercase()),
                        ACCENT,
                    );
                    pill(ui, &format!("v{APP_VERSION}"), TEXT_MUTED);
                });
                ui.label(
                    RichText::new(
                        "Self-contained native Linux installer — OpenGL 4.6 + Wine64 Wwise audio",
                    )
                    .size(12.5)
                    .color(TEXT_SECONDARY),
                );
            });
        });
        ui.add_space(10.0);
    }

    fn render_configure(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        if !PAYLOAD_EMBEDDED {
            egui::Frame::new()
                .fill(Color32::from_rgba_unmultiplied(248, 113, 113, 28))
                .stroke(Stroke::new(1.0_f32, STATUS_ERR))
                .corner_radius(CornerRadius::same(10))
                .inner_margin(Margin::same(12))
                .show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ui.label(
                        RichText::new(
                            "Development build: no embedded payload. Run `python3 dopamine.py installer` to package dist/DopamineBH-Setup-linux-x86_64.",
                        )
                        .color(STATUS_ERR)
                        .size(12.5),
                    );
                });
            ui.add_space(8.0);
        }

        // System Prerequisites card
        accent_card(ui, ACCENT, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new("System Prerequisites")
                        .size(15.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if secondary_button(ui, "Re-scan", Vec2::new(82.0, 26.0), true).clicked() {
                        self.prereqs = probe_prerequisites();
                    }
                });
            });
            ui.add_space(6.0);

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
                    "Wine / Proton Wwise audio bridge ready (PipeWire / PulseAudio)"
                        .to_string(),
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
        });

        ui.add_space(10.0);

        // Destination Folder card
        card(ui, |ui| {
            ui.label(
                RichText::new("Install Location")
                    .size(14.5)
                    .strong()
                    .color(TEXT_PRIMARY),
            );
            ui.label(
                RichText::new(
                    "User-writable directory (defaults to $XDG_DATA_HOME/DopamineBH or ~/.local/share/DopamineBH).",
                )
                .size(11.5)
                .color(TEXT_MUTED),
            );
            ui.add_space(6.0);
            ui.horizontal(|ui| {
                ui.add(
                    egui::TextEdit::singleline(&mut self.dir_buf)
                        .desired_width((ui.available_width() - 92.0).max(200.0)),
                );
                if secondary_button(ui, "Default", Vec2::new(80.0, 28.0), true).clicked() {
                    self.dir_buf = deps::default_install_dir().to_string_lossy().to_string();
                }
            });
        });

        ui.add_space(10.0);

        // Install Options card
        card(ui, |ui| {
            ui.label(
                RichText::new("Install Options")
                    .size(14.5)
                    .strong()
                    .color(TEXT_PRIMARY),
            );
            ui.add_space(4.0);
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
            ui.checkbox(&mut self.opts.install_deps, pkg_mgr_label);
            let wine_label = if distro == LinuxDistro::FedoraAtomic {
                "Include MinGW-w64 (builds Wwise audio helper for Steam Proton / Wine)"
            } else {
                "Include Wine (wine / winegcc / winebuild) for native Wwise game audio"
            };
            ui.add_enabled(
                self.opts.install_deps,
                egui::Checkbox::new(&mut self.opts.with_wine, wine_label),
            );
            ui.checkbox(
                &mut self.opts.bootstrap_toolchain,
                "Bootstrap portable Haxe / HashLink / Heaps / JRE / FFDec now (dopamine.py setup)",
            );
            ui.checkbox(
                &mut self.opts.create_app_menu,
                "Create Application Menu entry (~/.local/share/applications) & ~/.local/bin/dopamine-studio",
            );
            ui.checkbox(
                &mut self.opts.create_desktop_shortcut,
                "Create Desktop shortcut (~/Desktop/DopamineBH Studio.desktop)",
            );
        });

        ui.add_space(12.0);
        ui.horizontal(|ui| {
            if secondary_button(ui, "Cancel", Vec2::new(100.0, 36.0), true).clicked() {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                let can_install = PAYLOAD_EMBEDDED && !self.dir_buf.trim().is_empty();
                if primary_button(
                    ui,
                    "Install DopamineBH Studio",
                    ACCENT,
                    Vec2::new(225.0, 38.0),
                    can_install,
                )
                .clicked()
                {
                    self.start_install();
                }
            });
        });
    }

    fn render_installing(&mut self, ui: &mut egui::Ui) {
        let (cur, tot, ref label) = self.progress;
        accent_card(ui, ACCENT, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(format!("Step {cur}/{tot}: {label}"))
                        .size(15.0)
                        .strong()
                        .color(TEXT_PRIMARY),
                );
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    status_dot_pill(ui, "INSTALLING", ACCENT);
                });
            });
            ui.add_space(8.0);
            let frac = if tot > 0 {
                (cur as f32 / tot as f32).clamp(0.0, 1.0)
            } else {
                0.0
            };
            ui.add(
                egui::ProgressBar::new(frac)
                    .fill(ACCENT)
                    .animate(true)
                    .desired_height(10.0),
            );
        });

        ui.add_space(10.0);
        render_log_box(ui, &self.logs, 310.0);
    }

    fn render_finished(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        let banner_col = if self.done_ok { STATUS_OK } else { STATUS_ERR };
        let status_label = if self.done_ok {
            "INSTALL COMPLETE"
        } else {
            "INSTALL FAILED"
        };

        accent_card(ui, banner_col, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(if self.done_ok {
                        "DopamineBH Studio is ready!"
                    } else {
                        "Installation did not complete"
                    })
                    .size(16.0)
                    .strong()
                    .color(banner_col),
                );
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    status_dot_pill(ui, status_label, banner_col);
                });
            });
            ui.add_space(4.0);
            ui.label(
                RichText::new(&self.done_summary)
                    .size(13.0)
                    .color(TEXT_PRIMARY),
            );
            if self.done_ok {
                ui.label(
                    RichText::new(format!(
                        "Uninstall anytime via {}/uninstall-dopaminebh.sh (never modifies Steam Brawlhalla).",
                        self.installed_dir.display()
                    ))
                    .size(11.5)
                    .color(TEXT_MUTED),
                );
            }
            if let Some(ref cmd) = self.fallback_cmd {
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new(cmd)
                            .monospace()
                            .size(11.5)
                            .color(STATUS_WARN),
                    );
                    if secondary_button(ui, "Copy command", Vec2::new(115.0, 26.0), true).clicked() {
                        ctx.copy_text(cmd.clone());
                    }
                });
            } else if !self.done_ok {
                if let Some((_, _, human)) = distro_install_command(
                    self.prereqs.resolved_distro(),
                    self.opts.with_wine,
                ) {
                    ui.add_space(4.0);
                    ui.label(
                        RichText::new(format!("Manual package install: {human}"))
                            .monospace()
                            .size(11.0)
                            .color(TEXT_MUTED),
                    );
                }
            }
            if let Some(ref err) = self.launch_error {
                ui.add_space(4.0);
                ui.label(RichText::new(err).color(STATUS_ERR).size(12.0));
            }
        });

        ui.add_space(10.0);
        render_log_box(ui, &self.logs, 240.0);
        ui.add_space(12.0);

        ui.horizontal(|ui| {
            if !self.done_ok
                && secondary_button(ui, "Back to Configure", Vec2::new(150.0, 36.0), true).clicked()
            {
                self.stage = Stage::Configure;
            }
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if secondary_button(ui, "Close", Vec2::new(96.0, 36.0), true).clicked() {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                }
                if self.done_ok
                    && primary_button(
                        ui,
                        "Launch DopamineBH Studio",
                        ACCENT,
                        Vec2::new(220.0, 36.0),
                        true,
                    )
                    .clicked()
                {
                    match launch_installed_studio(
                        &self.installed_dir,
                        self.installed_python.as_deref(),
                    ) {
                        Ok(()) => ctx.send_viewport_cmd(egui::ViewportCommand::Close),
                        Err(e) => self.launch_error = Some(e),
                    }
                }
            });
        });
    }
}

impl eframe::App for InstallerApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_events();
        if self.stage == Stage::Installing {
            ctx.request_repaint_after(Duration::from_millis(80));
        }
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(BG_CANVAS).inner_margin(Margin::same(18)))
            .show(ctx, |ui| {
                self.render_header(ui);
                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show(ui, |ui| match self.stage {
                        Stage::Configure => self.render_configure(ui, ctx),
                        Stage::Installing => self.render_installing(ui),
                        Stage::Finished => self.render_finished(ui, ctx),
                    });
            });
    }
}

fn status_row(
    ui: &mut egui::Ui,
    title: &str,
    detail: &str,
    badge: &str,
    badge_color: Color32,
) {
    ui.horizontal(|ui| {
        ui.vertical(|ui| {
            ui.label(
                RichText::new(title)
                    .size(13.0)
                    .strong()
                    .color(TEXT_PRIMARY),
            );
            ui.label(RichText::new(detail).size(11.5).color(TEXT_MUTED));
        });
        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
            pill(ui, badge, badge_color);
        });
    });
    ui.add_space(4.0);
}

fn render_log_box(ui: &mut egui::Ui, logs: &VecDeque<String>, height: f32) {
    egui::Frame::new()
        .fill(BG_TERMINAL)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::same(10))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            egui::ScrollArea::vertical()
                .max_height(height)
                .stick_to_bottom(true)
                .show(ui, |ui| {
                    for line in logs {
                        let col = if line.starts_with("ERROR:") || line.starts_with("[err]") {
                            STATUS_ERR
                        } else if line.starts_with("Warning:") || line.starts_with("Note:") {
                            STATUS_WARN
                        } else if line.starts_with("$ ") {
                            ACCENT
                        } else {
                            TEXT_SECONDARY
                        };
                        ui.label(RichText::new(line).monospace().size(11.5).color(col));
                    }
                });
        });
}

fn print_help() {
    println!("DopamineBH Studio Linux Setup v{APP_VERSION}");
    println!("Usage: DopamineBH-Setup-linux-x86_64 [OPTIONS]");
    println!("  --silent, -s        Run headless installation without GUI");
    println!("  --dir <path>        Override install directory (default: $XDG_DATA_HOME/DopamineBH)");
    println!("  --skip-deps         Skip system package installation (pacman/apt-get/dnf/brew)");
    println!("  --with-wine         Include Wine packages for Wwise game audio (default)");
    println!("  --no-wine           Skip optional Wine packages");
    println!("  --skip-toolchain    Skip `dopamine.py setup` portable toolchain bootstrap");
    println!("  --no-shortcuts      Skip Application Menu entry, ~/.local/bin symlink, and Desktop shortcut");
    println!("  --no-desktop        Skip Desktop shortcut only");
    println!("  --no-app-menu       Skip Application Menu entry and ~/.local/bin symlink");
    println!("  -h, --help          Show this help message");
}

fn run_silent(opts: InstallOptions) -> i32 {
    let (tx, rx) = mpsc::channel();
    let handle = thread::spawn(move || {
        run_full_install(PAYLOAD_BYTES, opts, false, tx);
    });
    let mut exit_code = 1;
    while let Ok(ev) = rx.recv() {
        match ev {
            InstallEvent::Step {
                current,
                total,
                label,
            } => println!("=== [{current}/{total}] {label} ==="),
            InstallEvent::Log(line) => println!("{line}"),
            InstallEvent::Finished {
                ok,
                summary,
                fallback_cmd,
                ..
            } => {
                println!("{summary}");
                if let Some(cmd) = fallback_cmd {
                    println!("Manual command: {cmd}");
                }
                exit_code = if ok { 0 } else { 1 };
                break;
            }
        }
    }
    let _ = handle.join();
    exit_code
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let cli = match parse_cli(&args) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("error: {e}");
            print_help();
            std::process::exit(2);
        }
    };

    if cli.help {
        print_help();
        return;
    }

    if cli.silent {
        std::process::exit(run_silent(cli.opts));
    }

    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([740.0, 680.0])
            .with_min_inner_size([640.0, 560.0])
            .with_title("DopamineBH Studio Setup — Linux"),
        ..Default::default()
    };

    let init_opts = cli.opts;
    if let Err(e) = eframe::run_native(
        "DopamineBH Studio Setup",
        options,
        Box::new(move |cc| {
            apply_theme(&cc.egui_ctx, ACCENT);
            Ok(Box::new(InstallerApp::new(init_opts)))
        }),
    ) {
        eprintln!("Failed to open Setup UI: {e}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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
        let parsed = parse_cli(&args).expect("parse ok");
        assert!(parsed.silent);
        assert!(!parsed.help);
        assert_eq!(parsed.opts.install_dir, PathBuf::from("/tmp/dbh-test"));
        assert!(!parsed.opts.install_deps);
        assert!(!parsed.opts.with_wine);
        assert!(!parsed.opts.bootstrap_toolchain);
        assert!(!parsed.opts.create_app_menu);
        assert!(!parsed.opts.create_desktop_shortcut);

        let wine_on: Vec<String> = ["setup", "--no-wine", "--with-wine", "--no-desktop"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        let parsed2 = parse_cli(&wine_on).expect("parse ok");
        assert!(parsed2.opts.with_wine);
        assert!(parsed2.opts.create_app_menu);
        assert!(!parsed2.opts.create_desktop_shortcut);

        let missing_dir: Vec<String> = ["setup", "--dir"].iter().map(|s| s.to_string()).collect();
        assert!(parse_cli(&missing_dir).is_err());

        let unknown: Vec<String> = ["setup", "--bogus"].iter().map(|s| s.to_string()).collect();
        assert!(parse_cli(&unknown).is_err());
    }

    #[test]
    fn render_wizard_stages_headless() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, ACCENT);
        let mut app = InstallerApp::new(InstallOptions::default());
        app.push_log("$ pacman -S --needed --noconfirm sdl2".to_string());
        app.push_log("Warning: optional Wine skipped".to_string());

        for stage in [Stage::Configure, Stage::Installing, Stage::Finished] {
            app.stage = stage;
            app.done_ok = stage == Stage::Finished;
            app.done_summary = "Installed cleanly".to_string();
            let _ = ctx.run(egui::RawInput::default(), |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| {
                    app.render_header(ui);
                    match app.stage {
                        Stage::Configure => app.render_configure(ui, ctx),
                        Stage::Installing => app.render_installing(ui),
                        Stage::Finished => app.render_finished(ui, ctx),
                    }
                });
            });
        }
    }
}
