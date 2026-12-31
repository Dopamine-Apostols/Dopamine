use crate::theme::{
    accent_card, apply_theme, card, pill, primary_button, secondary_button, status_dot_pill,
    BG_CANVAS, BG_TERMINAL, BORDER_SUBTLE, STATUS_ERR, STATUS_OK, STATUS_WARN, TEXT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY,
};
use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke, Vec2};
use std::collections::VecDeque;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver, Sender};
use std::thread;
use std::time::Duration;

#[derive(Debug, Clone)]
pub enum InstallEvent {
    Step {
        current: u32,
        total: u32,
        label: String,
    },
    Log(String),
    Done {
        ok: bool,
        summary: String,
        install_target: PathBuf,
        python_exe: Option<PathBuf>,
        fallback_cmd: Option<String>,
    },
}

pub fn emit_log(tx: &Sender<InstallEvent>, msg: impl Into<String>) {
    let _ = tx.send(InstallEvent::Log(msg.into()));
}

pub fn emit_step(tx: &Sender<InstallEvent>, current: u32, total: u32, label: impl Into<String>) {
    let _ = tx.send(InstallEvent::Step {
        current,
        total,
        label: label.into(),
    });
}

#[derive(Debug, Clone)]
pub struct CommonInstallOptions {
    pub install_dir: PathBuf,
    pub install_deps: bool,
    pub bootstrap_toolchain: bool,
    pub telemetry_opt_in: bool,
}

impl CommonInstallOptions {
    pub fn with_default_dir(install_dir: PathBuf) -> Self {
        Self {
            install_dir,
            install_deps: true,
            bootstrap_toolchain: true,
            telemetry_opt_in: true,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExtraFlagResult {
    Handled,
    Help,
    Silent,
}

#[derive(Debug, Clone)]
pub struct ParsedCli {
    pub silent: bool,
    pub help: bool,
    pub common: CommonInstallOptions,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum InstallerStage {
    Configure,
    Installing,
    Finished,
}

/// OS-specific installer hooks plugged into the shared `InstallerApp` wizard and CLI runner.
pub trait PlatformInstaller: 'static {
    fn window_title(&self) -> String;
    fn window_size(&self) -> Vec2 {
        Vec2::new(760.0, 640.0)
    }
    fn min_window_size(&self) -> Vec2 {
        Vec2::new(660.0, 560.0)
    }
    fn accent_color(&self) -> Color32;
    fn header_badge(&self) -> String;
    fn subtitle(&self) -> String;
    fn payload_embedded(&self) -> bool;
    fn dev_placeholder_warning(&self) -> Option<String> {
        None
    }
    fn default_install_dir(&self) -> PathBuf;
    fn resolve_install_target(&self, dir: &Path) -> PathBuf {
        dir.to_path_buf()
    }
    fn dir_arg_error(&self) -> &'static str {
        "--dir requires a directory path"
    }
    fn parse_extra_flag(&mut self, _arg: &str) -> Option<Result<ExtraFlagResult, String>> {
        None
    }
    fn help_text(&self) -> String;
    fn print_help_on_cli_error(&self) -> bool {
        false
    }
    fn rescan_prerequisites(&mut self);
    fn prereq_badge(&self) -> Option<String> {
        None
    }
    fn render_prerequisites(&self, ui: &mut egui::Ui);
    fn location_section_title(&self) -> &'static str {
        "Installation Location & Components"
    }
    fn location_label(&self) -> &'static str {
        "Folder:"
    }
    fn location_hint(&self) -> Option<&'static str> {
        None
    }
    fn location_presets(&self) -> Vec<(&'static str, PathBuf)> {
        vec![("Default", self.default_install_dir())]
    }
    fn render_options(&mut self, ui: &mut egui::Ui, common: &mut CommonInstallOptions);
    fn render_finished_extra(
        &self,
        _ui: &mut egui::Ui,
        _ctx: &egui::Context,
        _done_ok: bool,
        _install_target: &Path,
        _fallback_cmd: Option<&str>,
    ) {
    }
    fn spawn_install(
        &self,
        common: CommonInstallOptions,
        gui_mode: bool,
        tx: Sender<InstallEvent>,
    ) -> thread::JoinHandle<()>;
    fn launch_installed(
        &self,
        install_target: &Path,
        python_exe: Option<&Path>,
    ) -> Result<(), String>;
}

pub fn parse_cli_args<P: PlatformInstaller>(
    platform: &mut P,
    args: &[String],
) -> Result<ParsedCli, String> {
    let mut cli = ParsedCli {
        silent: false,
        help: false,
        common: CommonInstallOptions::with_default_dir(platform.default_install_dir()),
    };
    let mut i = 1;
    while i < args.len() {
        let arg = args[i].as_str();
        match arg {
            "-h" | "--help" => cli.help = true,
            "--silent" => cli.silent = true,
            "--skip-deps" => cli.common.install_deps = false,
            "--skip-toolchain" => cli.common.bootstrap_toolchain = false,
            "--telemetry-opt-in" => cli.common.telemetry_opt_in = true,
            "--no-telemetry" => cli.common.telemetry_opt_in = false,
            "--dir" => {
                i += 1;
                if i >= args.len() {
                    return Err(platform.dir_arg_error().to_string());
                }
                cli.common.install_dir = PathBuf::from(&args[i]);
            }
            other => match platform.parse_extra_flag(other) {
                Some(Ok(ExtraFlagResult::Handled)) => {}
                Some(Ok(ExtraFlagResult::Help)) => cli.help = true,
                Some(Ok(ExtraFlagResult::Silent)) => cli.silent = true,
                Some(Err(e)) => return Err(e),
                None => return Err(format!("Unknown argument: {other}")),
            },
        }
        i += 1;
    }
    Ok(cli)
}

pub fn status_row(ui: &mut egui::Ui, label: &str, detail: &str, badge: &str, badge_color: Color32) {
    ui.horizontal(|ui| {
        status_dot_pill(ui, badge, badge_color);
        ui.add_space(4.0);
        ui.label(RichText::new(label).size(12.5).strong().color(TEXT_PRIMARY));
        ui.label(RichText::new("—").size(12.5).color(TEXT_MUTED));
        ui.label(RichText::new(detail).size(12.0).color(TEXT_SECONDARY));
    });
    ui.add_space(4.0);
}

pub fn render_log_box(ui: &mut egui::Ui, logs: &VecDeque<String>, accent: Color32, height: f32) {
    egui::Frame::new()
        .fill(BG_TERMINAL)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::same(12))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            let row_h = 16.0_f32;
            egui::ScrollArea::both()
                .max_height(height)
                .stick_to_bottom(true)
                .show_rows(ui, row_h, logs.len(), |ui, range| {
                    for idx in range {
                        let line = &logs[idx];
                        let col = if line.starts_with("ERROR:") || line.starts_with("[err]") {
                            STATUS_ERR
                        } else if line.starts_with("Warning:") || line.starts_with("Note:") {
                            STATUS_WARN
                        } else if line.starts_with("$ ") {
                            accent
                        } else {
                            TEXT_SECONDARY
                        };
                        ui.add(
                            egui::Label::new(RichText::new(line).size(11.5).monospace().color(col))
                                .wrap_mode(egui::TextWrapMode::Extend),
                        );
                    }
                });
        });
}

pub struct InstallerApp<P: PlatformInstaller> {
    pub platform: P,
    pub stage: InstallerStage,
    pub common: CommonInstallOptions,
    dir_buf: String,
    rx: Option<Receiver<InstallEvent>>,
    progress: (u32, u32, String),
    logs: VecDeque<String>,
    pub done_ok: bool,
    pub done_summary: String,
    installed_target: PathBuf,
    installed_python: Option<PathBuf>,
    fallback_cmd: Option<String>,
    launch_error: Option<String>,
}

impl<P: PlatformInstaller> InstallerApp<P> {
    pub fn new(platform: P, common: CommonInstallOptions) -> Self {
        let dir_buf = common.install_dir.to_string_lossy().to_string();
        let installed_target = platform.resolve_install_target(&common.install_dir);
        Self {
            platform,
            stage: InstallerStage::Configure,
            common,
            dir_buf,
            rx: None,
            progress: (0, 6, "Ready to install".to_string()),
            logs: VecDeque::with_capacity(800),
            done_ok: false,
            done_summary: String::new(),
            installed_target,
            installed_python: None,
            fallback_cmd: None,
            launch_error: None,
        }
    }

    pub fn push_log(&mut self, line: String) {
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
        self.common.install_dir = PathBuf::from(trimmed);
        self.installed_target = self
            .platform
            .resolve_install_target(&self.common.install_dir);
        self.logs.clear();
        self.fallback_cmd = None;
        self.launch_error = None;
        self.stage = InstallerStage::Installing;
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        let _ = self.platform.spawn_install(self.common.clone(), true, tx);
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
                    install_target,
                    python_exe,
                    fallback_cmd,
                } => {
                    self.done_ok = ok;
                    self.done_summary = summary;
                    self.installed_target = install_target;
                    self.installed_python = python_exe;
                    self.fallback_cmd = fallback_cmd;
                    self.stage = InstallerStage::Finished;
                    finished = true;
                }
            }
        }
        if finished {
            self.rx = None;
            self.platform.rescan_prerequisites();
        }
    }

    pub fn render_ui(&mut self, ctx: &egui::Context) {
        let accent = self.platform.accent_color();
        let payload_embedded = self.platform.payload_embedded();

        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(BG_CANVAS)
                    .inner_margin(Margin::same(22)),
            )
            .show(ctx, |ui| {
                // Header
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new("DOPAMINE")
                            .size(22.0)
                            .strong()
                            .color(TEXT_PRIMARY),
                    );
                    ui.label(RichText::new("BH").size(22.0).strong().color(accent));
                    ui.add_space(6.0);
                    pill(ui, &self.platform.header_badge(), accent);
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        let (lbl, col) = if payload_embedded {
                            ("OFFLINE PAYLOAD READY", STATUS_OK)
                        } else {
                            ("DEV PLACEHOLDER", STATUS_WARN)
                        };
                        status_dot_pill(ui, lbl, col);
                    });
                });
                ui.add_space(4.0);
                ui.label(
                    RichText::new(self.platform.subtitle())
                        .size(12.5)
                        .color(TEXT_SECONDARY),
                );
                ui.add_space(14.0);

                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show(ui, |ui| match self.stage {
                        InstallerStage::Configure => {
                            if !payload_embedded {
                                if let Some(msg) = self.platform.dev_placeholder_warning() {
                                    egui::Frame::new()
                                        .fill(Color32::from_rgba_unmultiplied(248, 113, 113, 28))
                                        .stroke(Stroke::new(1.0_f32, STATUS_ERR))
                                        .corner_radius(CornerRadius::same(10))
                                        .inner_margin(Margin::same(12))
                                        .show(ui, |ui| {
                                            ui.set_width(ui.available_width());
                                            ui.label(
                                                RichText::new(msg).color(STATUS_ERR).size(12.5),
                                            );
                                        });
                                    ui.add_space(10.0);
                                }
                            }

                            card(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new("Detected System Prerequisites")
                                            .size(14.0)
                                            .strong()
                                            .color(TEXT_PRIMARY),
                                    );
                                    if let Some(badge) = self.platform.prereq_badge() {
                                        ui.with_layout(
                                            egui::Layout::right_to_left(egui::Align::Center),
                                            |ui| {
                                                pill(ui, &badge, accent);
                                            },
                                        );
                                    }
                                });
                                ui.add_space(8.0);
                                self.platform.render_prerequisites(ui);
                            });

                            ui.add_space(12.0);

                            let presets = self.platform.location_presets();
                            let presets_width: f32 = presets
                                .iter()
                                .map(|(lbl, _)| (lbl.len() as f32 * 7.5 + 24.0).max(78.0) + 8.0)
                                .sum();

                            card(ui, |ui| {
                                ui.label(
                                    RichText::new(self.platform.location_section_title())
                                        .size(14.0)
                                        .strong()
                                        .color(TEXT_PRIMARY),
                                );
                                if let Some(hint) = self.platform.location_hint() {
                                    ui.label(RichText::new(hint).size(11.5).color(TEXT_MUTED));
                                }
                                ui.add_space(8.0);
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new(self.platform.location_label())
                                            .size(12.5)
                                            .color(TEXT_SECONDARY),
                                    );
                                    let field_w =
                                        (ui.available_width() - presets_width - 8.0).max(180.0);
                                    ui.add(
                                        egui::TextEdit::singleline(&mut self.dir_buf)
                                            .desired_width(field_w),
                                    );
                                    for (lbl, target) in &presets {
                                        let btn_w = (lbl.len() as f32 * 7.5 + 24.0).max(78.0);
                                        if secondary_button(ui, lbl, Vec2::new(btn_w, 28.0), true)
                                            .clicked()
                                        {
                                            self.dir_buf = target.to_string_lossy().to_string();
                                        }
                                    }
                                });
                                ui.add_space(10.0);
                                self.platform.render_options(ui, &mut self.common);
                                ui.add_space(6.0);
                                ui.separator();
                                ui.add_space(4.0);
                                ui.checkbox(
                                    &mut self.common.telemetry_opt_in,
                                    "Share anonymous performance telemetry",
                                );
                                ui.label(
                                    RichText::new(
                                        "Sends post-session FPS, frame-time percentiles, RSS RAM, CPU%, OS/GPU family, and renderer/audio settings. Never collects Steam IDs, usernames, IPs, paths, or replay data.",
                                    )
                                    .size(11.0)
                                    .color(TEXT_MUTED),
                                );
                            });

                            ui.add_space(14.0);
                            ui.with_layout(
                                egui::Layout::right_to_left(egui::Align::Center),
                                |ui| {
                                    let can_install =
                                        payload_embedded && !self.dir_buf.trim().is_empty();
                                    if primary_button(
                                        ui,
                                        "Install DopamineBH Studio",
                                        accent,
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
                                        self.platform.rescan_prerequisites();
                                    }
                                    if secondary_button(ui, "Cancel", Vec2::new(88.0, 36.0), true)
                                        .clicked()
                                    {
                                        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                                    }
                                },
                            );
                        }

                        InstallerStage::Installing => {
                            let (cur, tot, ref lbl) = self.progress;
                            let frac = if tot > 0 {
                                (cur as f32 / tot as f32).clamp(0.0, 1.0)
                            } else {
                                0.0
                            };
                            accent_card(ui, accent, |ui| {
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
                                        .fill(accent)
                                        .animate(true)
                                        .desired_height(10.0)
                                        .show_percentage(),
                                );
                            });
                            ui.add_space(12.0);
                            render_log_box(ui, &self.logs, accent, 340.0);
                        }

                        InstallerStage::Finished => {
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
                                self.platform.render_finished_extra(
                                    ui,
                                    ctx,
                                    self.done_ok,
                                    &self.installed_target,
                                    self.fallback_cmd.as_deref(),
                                );
                                if let Some(err) = &self.launch_error {
                                    ui.add_space(6.0);
                                    ui.label(RichText::new(err).size(12.0).color(STATUS_ERR));
                                }
                            });

                            ui.add_space(12.0);
                            render_log_box(ui, &self.logs, accent, 260.0);
                            ui.add_space(14.0);

                            ui.with_layout(
                                egui::Layout::right_to_left(egui::Align::Center),
                                |ui| {
                                    if self.done_ok
                                        && primary_button(
                                            ui,
                                            "Launch DopamineBH Studio",
                                            accent,
                                            Vec2::new(210.0, 36.0),
                                            true,
                                        )
                                        .clicked()
                                    {
                                        match self.platform.launch_installed(
                                            &self.installed_target,
                                            self.installed_python.as_deref(),
                                        ) {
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
                                        self.stage = InstallerStage::Configure;
                                    }
                                    if secondary_button(ui, "Close", Vec2::new(88.0, 36.0), true)
                                        .clicked()
                                    {
                                        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                                    }
                                },
                            );
                        }
                    });
            });
    }
}

impl<P: PlatformInstaller> eframe::App for InstallerApp<P> {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_events();
        if self.stage == InstallerStage::Installing {
            ctx.request_repaint_after(Duration::from_millis(60));
        }
        self.render_ui(ctx);
    }
}

pub fn run_silent<P: PlatformInstaller>(platform: &P, common: CommonInstallOptions) -> i32 {
    let (tx, rx) = mpsc::channel();
    let handle = platform.spawn_install(common, false, tx);
    let mut exit_code = 1;
    for ev in rx {
        match ev {
            InstallEvent::Step {
                current,
                total,
                label,
            } => println!("step {current}/{total}: {label}"),
            InstallEvent::Log(line) => println!("{line}"),
            InstallEvent::Done {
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

pub fn run_installer<P: PlatformInstaller>(mut platform: P) -> eframe::Result<()> {
    let raw_args: Vec<String> = std::env::args().collect();
    let cli = match parse_cli_args(&mut platform, &raw_args) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("Error: {e}");
            if platform.print_help_on_cli_error() {
                println!("{}", platform.help_text());
            }
            std::process::exit(2);
        }
    };
    if cli.help {
        println!("{}", platform.help_text());
        return Ok(());
    }
    if cli.silent {
        std::process::exit(run_silent(&platform, cli.common));
    }

    let accent = platform.accent_color();
    let native_options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title(platform.window_title())
            .with_inner_size(platform.window_size())
            .with_min_inner_size(platform.min_window_size()),
        ..Default::default()
    };

    let common = cli.common;
    eframe::run_native(
        "DopamineBH Studio Setup",
        native_options,
        Box::new(move |cc| {
            apply_theme(&cc.egui_ctx, accent);
            Ok(Box::new(InstallerApp::new(platform, common)))
        }),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    struct MockInstaller {
        extra_flag_seen: bool,
        succeed: bool,
    }

    impl PlatformInstaller for MockInstaller {
        fn window_title(&self) -> String {
            "Mock Setup".to_string()
        }
        fn accent_color(&self) -> Color32 {
            Color32::from_rgb(56, 189, 248)
        }
        fn header_badge(&self) -> String {
            "MOCK SETUP".to_string()
        }
        fn subtitle(&self) -> String {
            "Mock installer".to_string()
        }
        fn payload_embedded(&self) -> bool {
            true
        }
        fn default_install_dir(&self) -> PathBuf {
            PathBuf::from("/tmp/mock-default")
        }
        fn parse_extra_flag(&mut self, arg: &str) -> Option<Result<ExtraFlagResult, String>> {
            match arg {
                "--extra" => {
                    self.extra_flag_seen = true;
                    Some(Ok(ExtraFlagResult::Handled))
                }
                "/S" => Some(Ok(ExtraFlagResult::Silent)),
                _ => None,
            }
        }
        fn help_text(&self) -> String {
            "mock help".to_string()
        }
        fn rescan_prerequisites(&mut self) {}
        fn render_prerequisites(&self, _ui: &mut egui::Ui) {}
        fn render_options(&mut self, _ui: &mut egui::Ui, _common: &mut CommonInstallOptions) {}
        fn spawn_install(
            &self,
            common: CommonInstallOptions,
            _gui_mode: bool,
            tx: Sender<InstallEvent>,
        ) -> thread::JoinHandle<()> {
            let ok = self.succeed;
            thread::spawn(move || {
                emit_step(&tx, 1, 1, "Mock step");
                emit_log(&tx, "mock log");
                let _ = tx.send(InstallEvent::Done {
                    ok,
                    summary: if ok { "ok".into() } else { "fail".into() },
                    install_target: common.install_dir,
                    python_exe: None,
                    fallback_cmd: None,
                });
            })
        }
        fn launch_installed(&self, _: &Path, _: Option<&Path>) -> Result<(), String> {
            Ok(())
        }
    }

    #[test]
    fn parse_cli_args_handles_common_and_extra_flags() {
        let mut mock = MockInstaller {
            extra_flag_seen: false,
            succeed: true,
        };
        let args: Vec<String> = [
            "setup",
            "/S",
            "--dir",
            "/tmp/custom",
            "--skip-deps",
            "--skip-toolchain",
            "--extra",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect();
        let parsed = parse_cli_args(&mut mock, &args).expect("parse");
        assert!(parsed.silent);
        assert!(!parsed.help);
        assert_eq!(parsed.common.install_dir, PathBuf::from("/tmp/custom"));
        assert!(!parsed.common.install_deps);
        assert!(!parsed.common.bootstrap_toolchain);
        assert!(
            parsed.common.telemetry_opt_in,
            "installer telemetry option defaults to enabled"
        );
        assert!(mock.extra_flag_seen);

        let opt_out = parse_cli_args(
            &mut mock,
            &["setup".into(), "--silent".into(), "--no-telemetry".into()],
        )
        .expect("parse opt-out");
        assert!(!opt_out.common.telemetry_opt_in);

        let opt_in = parse_cli_args(
            &mut mock,
            &[
                "setup".into(),
                "--no-telemetry".into(),
                "--telemetry-opt-in".into(),
            ],
        )
        .expect("parse opt-in");
        assert!(opt_in.common.telemetry_opt_in);

        assert!(parse_cli_args(&mut mock, &["setup".into(), "--dir".into()]).is_err());
        assert!(parse_cli_args(&mut mock, &["setup".into(), "--unknown".into()]).is_err());
    }

    #[test]
    fn installer_wizard_defaults_telemetry_on_and_renders_headlessly() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, Color32::from_rgb(56, 189, 248));
        let mock = MockInstaller {
            extra_flag_seen: false,
            succeed: true,
        };
        let common = CommonInstallOptions::with_default_dir(mock.default_install_dir());
        assert!(common.telemetry_opt_in);
        let mut app = InstallerApp::new(mock, common);
        let out = ctx.run(egui::RawInput::default(), |ctx| {
            app.render_ui(ctx);
        });
        assert!(!out.shapes.is_empty());
        assert!(app.common.telemetry_opt_in);
    }

    #[test]
    fn run_silent_returns_zero_on_success_and_one_on_failure() {
        let ok_inst = MockInstaller {
            extra_flag_seen: false,
            succeed: true,
        };
        assert_eq!(
            run_silent(
                &ok_inst,
                CommonInstallOptions::with_default_dir(PathBuf::from("/tmp/a"))
            ),
            0
        );
        let fail_inst = MockInstaller {
            extra_flag_seen: false,
            succeed: false,
        };
        assert_eq!(
            run_silent(
                &fail_inst,
                CommonInstallOptions::with_default_dir(PathBuf::from("/tmp/b"))
            ),
            1
        );
    }

    struct RichMockInstaller {
        payload_embedded: bool,
        succeed: bool,
        launch_err: Option<String>,
        fallback_cmd: Option<String>,
        rescans: std::sync::Arc<std::sync::atomic::AtomicUsize>,
    }

    impl PlatformInstaller for RichMockInstaller {
        fn window_title(&self) -> String {
            "Rich Setup".to_string()
        }
        fn accent_color(&self) -> Color32 {
            Color32::from_rgb(56, 189, 248)
        }
        fn header_badge(&self) -> String {
            "RICH SETUP".to_string()
        }
        fn subtitle(&self) -> String {
            "Rich installer subtitle".to_string()
        }
        fn payload_embedded(&self) -> bool {
            self.payload_embedded
        }
        fn dev_placeholder_warning(&self) -> Option<String> {
            Some("Dev build has no embedded payload".to_string())
        }
        fn default_install_dir(&self) -> PathBuf {
            PathBuf::from("/tmp/rich-default")
        }
        fn parse_extra_flag(&mut self, arg: &str) -> Option<Result<ExtraFlagResult, String>> {
            match arg {
                "/? " | "/?" => Some(Ok(ExtraFlagResult::Help)),
                "--bad-extra" => Some(Err("bad extra flag".to_string())),
                _ => None,
            }
        }
        fn help_text(&self) -> String {
            "rich help".to_string()
        }
        fn rescan_prerequisites(&mut self) {
            self.rescans
                .fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        }
        fn prereq_badge(&self) -> Option<String> {
            Some("ARCH".to_string())
        }
        fn render_prerequisites(&self, ui: &mut egui::Ui) {
            status_row(ui, "Python", "3.12.0 detected", "OK", STATUS_OK);
        }
        fn location_hint(&self) -> Option<&'static str> {
            Some("Pick a writable folder")
        }
        fn location_presets(&self) -> Vec<(&'static str, PathBuf)> {
            vec![
                ("Default", self.default_install_dir()),
                ("Custom", PathBuf::from("/tmp/rich-custom")),
            ]
        }
        fn render_options(&mut self, ui: &mut egui::Ui, common: &mut CommonInstallOptions) {
            ui.checkbox(&mut common.install_deps, "Install deps");
        }
        fn spawn_install(
            &self,
            common: CommonInstallOptions,
            _gui_mode: bool,
            tx: Sender<InstallEvent>,
        ) -> thread::JoinHandle<()> {
            let ok = self.succeed;
            let fallback = self.fallback_cmd.clone();
            thread::spawn(move || {
                emit_step(&tx, 1, 2, "Extracting");
                emit_log(&tx, "$ extract payload");
                emit_log(&tx, "Note: minor note");
                emit_log(&tx, "Warning: minor warn");
                emit_log(&tx, "ERROR: sample err line");
                emit_log(&tx, "[err] stderr line");
                emit_log(&tx, "plain log line");
                let _ = tx.send(InstallEvent::Done {
                    ok,
                    summary: if ok {
                        "Installed successfully".into()
                    } else {
                        "Install failed".into()
                    },
                    install_target: common.install_dir,
                    python_exe: Some(PathBuf::from("/usr/bin/python3")),
                    fallback_cmd: fallback,
                });
            })
        }
        fn launch_installed(&self, _: &Path, _: Option<&Path>) -> Result<(), String> {
            match &self.launch_err {
                Some(e) => Err(e.clone()),
                None => Ok(()),
            }
        }
    }

    #[test]
    fn parse_cli_help_errors_and_trait_defaults() {
        let mut mock = MockInstaller {
            extra_flag_seen: false,
            succeed: true,
        };
        assert_eq!(mock.window_size(), Vec2::new(760.0, 640.0));
        assert_eq!(mock.min_window_size(), Vec2::new(660.0, 560.0));
        assert!(mock.dev_placeholder_warning().is_none());
        assert_eq!(
            mock.resolve_install_target(Path::new("/tmp/x")),
            PathBuf::from("/tmp/x")
        );
        assert_eq!(mock.dir_arg_error(), "--dir requires a directory path");
        assert!(!mock.print_help_on_cli_error());
        assert!(mock.prereq_badge().is_none());
        assert_eq!(
            mock.location_section_title(),
            "Installation Location & Components"
        );
        assert_eq!(mock.location_label(), "Folder:");
        assert!(mock.location_hint().is_none());
        assert_eq!(mock.location_presets().len(), 1);
        assert_eq!(mock.help_text(), "mock help");

        let help_short = parse_cli_args(&mut mock, &["setup".into(), "-h".into()]).unwrap();
        assert!(help_short.help);
        let help_long = parse_cli_args(&mut mock, &["setup".into(), "--help".into()]).unwrap();
        assert!(help_long.help);

        let mut rich = RichMockInstaller {
            payload_embedded: true,
            succeed: true,
            launch_err: None,
            fallback_cmd: Some("dopamine-studio".into()),
            rescans: std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0)),
        };
        let extra_help = parse_cli_args(&mut rich, &["setup".into(), "/?".into()]).unwrap();
        assert!(extra_help.help);
        let extra_err =
            parse_cli_args(&mut rich, &["setup".into(), "--bad-extra".into()]).unwrap_err();
        assert_eq!(extra_err, "bad extra flag");

        assert_eq!(
            run_silent(
                &rich,
                CommonInstallOptions::with_default_dir(PathBuf::from("/tmp/silent"))
            ),
            0
        );
    }

    #[test]
    fn installer_app_wizard_transitions_configure_installing_finished_and_back() {
        use crate::test_support::{click_at, find_text_center};
        use std::sync::atomic::{AtomicUsize, Ordering};
        use std::sync::Arc;

        let ctx = egui::Context::default();
        apply_theme(&ctx, Color32::from_rgb(56, 189, 248));
        let size = Vec2::new(820.0, 720.0);
        let screen = egui::Rect::from_min_size(egui::Pos2::ZERO, size);

        // 1. Placeholder mode renders warning banner and ignores empty dir_buf
        let rescans = Arc::new(AtomicUsize::new(0));
        let placeholder = RichMockInstaller {
            payload_embedded: false,
            succeed: true,
            launch_err: None,
            fallback_cmd: None,
            rescans: rescans.clone(),
        };
        let mut app = InstallerApp::new(
            placeholder,
            CommonInstallOptions::with_default_dir(PathBuf::from("/tmp/rich-default")),
        );
        // Exercise push_log 800-line ring buffer cap
        for i in 0..805 {
            app.push_log(format!("line {i}"));
        }
        assert_eq!(app.logs.len(), 800);
        assert_eq!(app.logs.front().map(String::as_str), Some("line 5"));

        app.dir_buf = "   ".to_string();
        app.start_install();
        assert_eq!(app.stage, InstallerStage::Configure);

        let out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| app.render_ui(ctx),
        );
        assert!(!out.shapes.is_empty());

        // 2. Full flow: preset click -> Re-scan -> Install -> Installing -> Finished (launch err & ok)
        let rescans = Arc::new(AtomicUsize::new(0));
        let rich = RichMockInstaller {
            payload_embedded: true,
            succeed: true,
            launch_err: Some("launch boom".into()),
            fallback_cmd: None,
            rescans: rescans.clone(),
        };
        let mut app = InstallerApp::new(
            rich,
            CommonInstallOptions::with_default_dir(PathBuf::from("/tmp/rich-default")),
        );

        let out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| app.render_ui(ctx),
        );
        if let Some(pos) = find_text_center(&out.shapes, "CUSTOM") {
            let _ = click_at(&ctx, size, pos, |ctx| app.render_ui(ctx));
            assert_eq!(app.dir_buf, "/tmp/rich-custom");
        }
        if let Some(pos) = find_text_center(&out.shapes, "RE-SCAN") {
            let _ = click_at(&ctx, size, pos, |ctx| app.render_ui(ctx));
            assert!(rescans.load(Ordering::Relaxed) >= 1);
        }
        let install_pos =
            find_text_center(&out.shapes, "INSTALL DOPAMINEBH STUDIO").expect("install button");
        let _ = click_at(&ctx, size, install_pos, |ctx| app.render_ui(ctx));
        assert_eq!(app.stage, InstallerStage::Installing);

        // Render Installing stage with total == 0 and total > 0 while polling events
        app.progress = (0, 0, "Preparing".into());
        let _ = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| app.render_ui(ctx),
        );

        let deadline = std::time::Instant::now() + Duration::from_secs(5);
        while app.stage == InstallerStage::Installing && std::time::Instant::now() < deadline {
            app.poll_events();
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(screen),
                    ..Default::default()
                },
                |ctx| app.render_ui(ctx),
            );
            if app.stage == InstallerStage::Installing {
                thread::sleep(Duration::from_millis(10));
            }
        }
        assert_eq!(app.stage, InstallerStage::Finished);
        assert!(app.done_ok);

        // Click Launch when launch_installed returns Err -> sets launch_error and renders it
        let fin_out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| app.render_ui(ctx),
        );
        let launch_pos =
            find_text_center(&fin_out.shapes, "LAUNCH DOPAMINEBH STUDIO").expect("launch button");
        let _ = click_at(&ctx, size, launch_pos, |ctx| app.render_ui(ctx));
        assert_eq!(app.launch_error.as_deref(), Some("launch boom"));
        // Render error label and then switch to Ok and click Launch again
        app.platform.launch_err = None;
        let _ = click_at(&ctx, size, launch_pos, |ctx| app.render_ui(ctx));

        // 3. Failing install -> Finished (done_ok == false) -> Back returns to Configure
        let failing = RichMockInstaller {
            payload_embedded: true,
            succeed: false,
            launch_err: None,
            fallback_cmd: None,
            rescans: Arc::new(AtomicUsize::new(0)),
        };
        let mut fail_app = InstallerApp::new(
            failing,
            CommonInstallOptions::with_default_dir(PathBuf::from("/tmp/rich-fail")),
        );
        fail_app.start_install();
        let deadline = std::time::Instant::now() + Duration::from_secs(5);
        while fail_app.stage == InstallerStage::Installing && std::time::Instant::now() < deadline {
            fail_app.poll_events();
            thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(fail_app.stage, InstallerStage::Finished);
        assert!(!fail_app.done_ok);
        let fail_out = ctx.run(
            egui::RawInput {
                screen_rect: Some(screen),
                ..Default::default()
            },
            |ctx| fail_app.render_ui(ctx),
        );
        let back_pos = find_text_center(&fail_out.shapes, "BACK").expect("back button");
        let _ = click_at(&ctx, size, back_pos, |ctx| fail_app.render_ui(ctx));
        assert_eq!(fail_app.stage, InstallerStage::Configure);
    }
}
