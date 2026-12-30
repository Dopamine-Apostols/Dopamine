use crate::app::StudioApp;
use crate::config::DopamineConfig;
use crate::platform::PlatformLauncher;
use crate::theme::{
    self, accent_card, card, choice_button, page_header, pill, primary_button, secondary_button,
    section_header, setting_row, toggle, STATUS_OK, STATUS_WARN, TEXT_SECONDARY,
};
use eframe::egui::{self, RichText, Vec2};

impl<P: PlatformLauncher> StudioApp<P> {
    pub(crate) fn ui_settings(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        let dirty = self.has_unsaved_changes();

        ui.horizontal(|ui| {
            ui.vertical(|ui| {
                page_header(
                    ui,
                    "Settings",
                    "Engine tuning, display pipeline, and OS-exclusive configuration.",
                );
            });
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if dirty {
                    pill(ui, "UNSAVED CHANGES", STATUS_WARN);
                } else {
                    pill(ui, "SAVED", STATUS_OK);
                }
            });
        });

        ui.add_space(14.0);

        // Two columns when the window is wide enough, as in the mockup; stacked otherwise.
        if ui.available_width() >= 1060.0 {
            ui.columns(2, |cols| {
                let (left, right) = cols.split_at_mut(1);
                self.settings_graphics_card(&mut left[0]);
                left[0].add_space(14.0);
                self.settings_engine_card(&mut left[0]);
                self.settings_platform_card(&mut right[0]);
            });
        } else {
            self.settings_graphics_card(ui);
            ui.add_space(14.0);
            self.settings_platform_card(ui);
            ui.add_space(14.0);
            self.settings_engine_card(ui);
        }

        ui.add_space(14.0);

        ui.horizontal(|ui| {
            if primary_button(ui, "Save Settings", accent, Vec2::new(144.0, 36.0), true).clicked() {
                self.persist_config();
            }
            if secondary_button(ui, "Reset OS Defaults", Vec2::new(156.0, 36.0), true).clicked() {
                self.cfg = DopamineConfig::for_platform(
                    self.platform.default_renderer(),
                    self.platform.default_audio_mode(),
                );
                self.extra_args_buf.clear();
                self.persist_config();
            }
        });
    }

    fn settings_graphics_card(&mut self, ui: &mut egui::Ui) {
        // 1. Graphics & Display card
        card(ui, |ui| {
            section_header(
                ui,
                "Graphics & Display",
                "Renderer backend, frame rate ceiling, and in-game HUD overlay.",
                None,
            );

            let renderers = self.platform.supported_renderers();
            let selected_renderer_label = renderers
                .iter()
                .find(|(id, _)| *id == self.cfg.renderer)
                .map(|(_, lbl)| (*lbl).to_string())
                .unwrap_or_else(|| self.cfg.renderer.clone());

            setting_row(
                ui,
                "Graphics Backend",
                "Native rendering driver compiled for this OS.",
                |ui| {
                    egui::ComboBox::from_id_salt("renderer")
                        .selected_text(selected_renderer_label)
                        .show_ui(ui, |ui| {
                            for (id, lbl) in renderers {
                                ui.selectable_value(
                                    &mut self.cfg.renderer,
                                    (*id).to_string(),
                                    *lbl,
                                );
                            }
                        });
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Display Mode",
                "Window presentation mode on launch.",
                |ui| {
                    egui::ComboBox::from_id_salt("display_mode")
                        .selected_text(&self.cfg.display_mode)
                        .show_ui(ui, |ui| {
                            for (val, lbl) in [
                                ("game", "Game Default"),
                                ("borderless", "Borderless Fullscreen"),
                                ("fullscreen", "Exclusive Fullscreen"),
                                ("windowed", "Windowed"),
                            ] {
                                ui.selectable_value(
                                    &mut self.cfg.display_mode,
                                    val.to_string(),
                                    lbl,
                                );
                            }
                        });
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Target FPS Cap",
                "Match or exceed your monitor refresh rate.",
                |ui| {
                    ui.add(
                        egui::DragValue::new(&mut self.cfg.fps_cap)
                            .range(0..=1000)
                            .suffix(" fps"),
                    );
                },
            );
            // Presets on their own line, as in the game's option pickers.
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 8.0;
                for preset in [60u32, 120, 144, 240, 360, 480, 0] {
                    let lbl = if preset == 0 {
                        "Max".to_string()
                    } else {
                        preset.to_string()
                    };
                    if choice_button(ui, &lbl, self.cfg.fps_cap == preset).clicked() {
                        self.cfg.fps_cap = preset;
                    }
                }
                ui.label(
                    RichText::new("0 = uncapped")
                        .monospace()
                        .size(12.0)
                        .color(TEXT_SECONDARY),
                );
            });
            ui.add_space(4.0);
            ui.separator();

            setting_row(
                ui,
                "VSync",
                "Synchronize swaps to vertical blank (adds 1-2 frames latency).",
                |ui| {
                    toggle(ui, &mut self.cfg.vsync);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Direct-Present Fast Path",
                "Skip redundant fullscreen backbuffer blit copies when screenshots are inactive.",
                |ui| {
                    toggle(ui, &mut self.cfg.direct_present);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "In-Game Performance Overlay",
                "Press F10 live in-game to cycle off / compact / full.",
                |ui| {
                    if self.cfg.perf_overlay != "off" {
                        egui::ComboBox::from_id_salt("perf_overlay_pos")
                            .width(120.0)
                            .selected_text(&self.cfg.perf_overlay_pos)
                            .show_ui(ui, |ui| {
                                for p in ["top-left", "top-right", "bottom-left", "bottom-right"] {
                                    ui.selectable_value(
                                        &mut self.cfg.perf_overlay_pos,
                                        p.to_string(),
                                        p,
                                    );
                                }
                            });
                    }
                    egui::ComboBox::from_id_salt("perf_overlay")
                        .width(150.0)
                        .selected_text(&self.cfg.perf_overlay)
                        .show_ui(ui, |ui| {
                            for (val, desc) in [
                                ("off", "Off"),
                                ("compact", "Compact"),
                                ("full", "Full + Graph"),
                            ] {
                                ui.selectable_value(
                                    &mut self.cfg.perf_overlay,
                                    val.to_string(),
                                    desc,
                                );
                            }
                        });
                },
            );
        });
    }

    fn settings_platform_card(&mut self, ui: &mut egui::Ui) {
        let accent = self.platform.accent_color();
        // 2. OS-Exclusive settings card (rendered by the active OS launcher crate!)
        accent_card(ui, accent, |ui| {
            section_header(
                ui,
                self.platform.exclusive_section_title(),
                self.platform.exclusive_section_subtitle(),
                Some((&self.platform.edition_badge(), accent)),
            );

            // Audio bridge mode (valid modes filtered strictly per OS)
            let audio_modes = self.platform.supported_audio_modes();
            let selected_audio_label = audio_modes
                .iter()
                .find(|(id, _)| *id == self.cfg.audio_mode)
                .map(|(_, lbl)| (*lbl).to_string())
                .unwrap_or_else(|| self.cfg.audio_mode.clone());

            setting_row(
                ui,
                "Wwise Audio Backend",
                "Audio bridge mode supported on this platform.",
                |ui| {
                    egui::ComboBox::from_id_salt("audio_mode")
                        .selected_text(selected_audio_label)
                        .show_ui(ui, |ui| {
                            for (id, lbl) in audio_modes {
                                ui.selectable_value(
                                    &mut self.cfg.audio_mode,
                                    (*id).to_string(),
                                    *lbl,
                                );
                            }
                        });
                },
            );
            ui.separator();

            self.platform.render_exclusive_settings(ui, &mut self.cfg);
        });
    }

    fn settings_engine_card(&mut self, ui: &mut egui::Ui) {
        // 3. Engine, GC & Network card
        card(ui, |ui| {
            section_header(
                ui,
                "Engine, GC & Rollback Network",
                "Low-level runtime tuning shared across all platforms.",
                None,
            );

            setting_row(
                ui,
                "Precision Frame Pacer",
                "Adaptive monotonic deadline sleep + micro-spin tail instead of busy yields.",
                |ui| {
                    toggle(ui, &mut self.cfg.precision_pacer);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "GC Heap Floor",
                "Minimum HashLink heap size before full collections trigger.",
                |ui| {
                    ui.add(
                        egui::Slider::new(&mut self.cfg.gc_min_base_mb, 64..=512).suffix(" MiB"),
                    );
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Mid-Match GC Deferral",
                "Suppress manual stop-the-world GC calls during active combat frames.",
                |ui| {
                    toggle(ui, &mut self.cfg.gc_defer_in_match);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Low-Latency Rollback UDP Socket",
                "Dedicated receive ringbuffer thread + 512 KB buffers + DSCP EF QoS.",
                |ui| {
                    toggle(ui, &mut self.cfg.fast_net);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Online Mode",
                "Official (BMG servers + Steam P2P training), P2P Only (blocks BMG servers, keeps Steam P2P), or Offline (no network).",
                |ui| {
                    let cur = self.cfg.effective_online_mode();
                    let label = match cur {
                        "p2p" => "P2P Only (No BMG)",
                        "offline" => "Offline (Isolated)",
                        _ => "Official + P2P",
                    };
                    let mut chosen = cur;
                    egui::ComboBox::from_id_salt("online_mode_combo")
                        .selected_text(label)
                        .width(190.0)
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut chosen, "official", "Official + P2P");
                            ui.selectable_value(&mut chosen, "p2p", "P2P Only (No BMG)");
                            ui.selectable_value(&mut chosen, "offline", "Offline (Isolated)");
                        });
                    if chosen != cur {
                        self.cfg.set_online_mode(chosen);
                    }
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Anonymous Performance Telemetry",
                "Opt-in post-session summary (OS, CPU/GPU family, renderer, audio mode, FPS / 1% low / frame-time percentiles, RSS RAM, CPU%). Zero PII: never sends Steam IDs, usernames, IPs, paths, or replay data.",
                |ui| {
                    toggle(ui, &mut self.cfg.telemetry_opt_in);
                },
            );
            ui.separator();

            setting_row(
                ui,
                "Extra Launch Flags",
                "Space-separated raw arguments passed to the client binary.",
                |ui| {
                    ui.add(
                        theme::dark_input(egui::TextEdit::singleline(&mut self.extra_args_buf))
                            .desired_width(240.0)
                            .hint_text("-unlockfps ..."),
                    );
                },
            );
        });
    }
}
