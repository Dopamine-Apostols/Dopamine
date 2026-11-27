use eframe::egui::{
    self, Color32, CornerRadius, Margin, Pos2, Rect, RichText, Shape, Stroke, StrokeKind, Vec2,
};
use std::collections::VecDeque;

pub const BG_CANVAS: Color32 = Color32::from_rgb(12, 15, 22);
pub const BG_SIDEBAR: Color32 = Color32::from_rgb(16, 20, 30);
pub const BG_CARD: Color32 = Color32::from_rgb(22, 28, 41);
pub const BG_CARD_ALT: Color32 = Color32::from_rgb(28, 35, 51);
pub const BG_INPUT: Color32 = Color32::from_rgb(13, 17, 26);
pub const BG_TERMINAL: Color32 = Color32::from_rgb(9, 12, 18);

pub const BORDER_SUBTLE: Color32 = Color32::from_rgb(38, 48, 70);
pub const BORDER_STRONG: Color32 = Color32::from_rgb(56, 70, 99);

pub const TEXT_PRIMARY: Color32 = Color32::from_rgb(236, 241, 249);
pub const TEXT_SECONDARY: Color32 = Color32::from_rgb(154, 168, 194);
pub const TEXT_MUTED: Color32 = Color32::from_rgb(102, 116, 145);

pub const STATUS_OK: Color32 = Color32::from_rgb(52, 211, 153);
pub const STATUS_WARN: Color32 = Color32::from_rgb(251, 191, 36);
pub const STATUS_ERR: Color32 = Color32::from_rgb(248, 113, 113);

pub fn with_alpha(c: Color32, alpha: u8) -> Color32 {
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha)
}

pub fn apply_theme(ctx: &egui::Context, accent: Color32) {
    let mut style = (*ctx.style()).clone();
    style.spacing.item_spacing = Vec2::new(10.0, 8.0);
    style.spacing.button_padding = Vec2::new(14.0, 8.0);
    style.spacing.window_margin = Margin::same(16);
    style.spacing.combo_width = 210.0;
    style.spacing.slider_width = 200.0;
    style.spacing.interact_size.y = 28.0;

    let mut v = egui::Visuals::dark();
    v.override_text_color = Some(TEXT_PRIMARY);
    v.panel_fill = BG_CANVAS;
    v.window_fill = BG_CARD;
    v.extreme_bg_color = BG_INPUT;
    v.faint_bg_color = BG_CARD_ALT;
    v.code_bg_color = BG_TERMINAL;
    v.hyperlink_color = accent;
    v.warn_fg_color = STATUS_WARN;
    v.error_fg_color = STATUS_ERR;

    v.selection.bg_fill = with_alpha(accent, 64);
    v.selection.stroke = Stroke::new(1.2_f32, accent);

    v.widgets.noninteractive.bg_fill = BG_CARD;
    v.widgets.noninteractive.weak_bg_fill = BG_CARD;
    v.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
    v.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, TEXT_SECONDARY);
    v.widgets.noninteractive.corner_radius = CornerRadius::same(8);

    v.widgets.inactive.bg_fill = BG_CARD_ALT;
    v.widgets.inactive.weak_bg_fill = BG_CARD_ALT;
    v.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, BORDER_SUBTLE);
    v.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
    v.widgets.inactive.corner_radius = CornerRadius::same(7);

    v.widgets.hovered.bg_fill = Color32::from_rgb(36, 46, 68);
    v.widgets.hovered.weak_bg_fill = Color32::from_rgb(36, 46, 68);
    v.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, with_alpha(accent, 180));
    v.widgets.hovered.fg_stroke = Stroke::new(1.2_f32, Color32::WHITE);
    v.widgets.hovered.corner_radius = CornerRadius::same(7);

    v.widgets.active.bg_fill = with_alpha(accent, 52);
    v.widgets.active.weak_bg_fill = with_alpha(accent, 52);
    v.widgets.active.bg_stroke = Stroke::new(1.2_f32, accent);
    v.widgets.active.fg_stroke = Stroke::new(1.4_f32, Color32::WHITE);
    v.widgets.active.corner_radius = CornerRadius::same(7);

    v.widgets.open.bg_fill = Color32::from_rgb(32, 41, 60);
    v.widgets.open.bg_stroke = Stroke::new(1.0_f32, accent);
    v.widgets.open.corner_radius = CornerRadius::same(7);

    v.window_corner_radius = CornerRadius::same(10);
    v.window_stroke = Stroke::new(1.0_f32, BORDER_STRONG);
    v.menu_corner_radius = CornerRadius::same(8);

    style.visuals = v;
    ctx.set_style(style);
}

pub fn card(ui: &mut egui::Ui, add_contents: impl FnOnce(&mut egui::Ui)) {
    egui::Frame::new()
        .fill(BG_CARD)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(16))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            add_contents(ui);
        });
}

pub fn accent_card(ui: &mut egui::Ui, accent: Color32, add_contents: impl FnOnce(&mut egui::Ui)) {
    egui::Frame::new()
        .fill(BG_CARD)
        .stroke(Stroke::new(1.0_f32, with_alpha(accent, 110)))
        .corner_radius(CornerRadius::same(12))
        .inner_margin(Margin::same(16))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            add_contents(ui);
        });
}

pub fn pill(ui: &mut egui::Ui, text: &str, color: Color32) {
    egui::Frame::new()
        .fill(with_alpha(color, 30))
        .stroke(Stroke::new(1.0_f32, with_alpha(color, 95)))
        .corner_radius(CornerRadius::same(20))
        .inner_margin(Margin::symmetric(9, 3))
        .show(ui, |ui| {
            ui.label(RichText::new(text).color(color).size(11.0).strong());
        });
}

pub fn status_dot_pill(ui: &mut egui::Ui, text: &str, color: Color32) {
    egui::Frame::new()
        .fill(with_alpha(color, 26))
        .stroke(Stroke::new(1.0_f32, with_alpha(color, 90)))
        .corner_radius(CornerRadius::same(20))
        .inner_margin(Margin::symmetric(10, 4))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 6.0;
                let (dot_rect, _) = ui.allocate_exact_size(Vec2::splat(7.0), egui::Sense::hover());
                ui.painter().circle_filled(dot_rect.center(), 3.5, color);
                ui.label(RichText::new(text).color(color).size(11.5).strong());
            });
        });
}

pub fn section_header(
    ui: &mut egui::Ui,
    title: &str,
    subtitle: &str,
    badge: Option<(&str, Color32)>,
) {
    ui.horizontal(|ui| {
        ui.label(RichText::new(title).size(15.5).strong().color(TEXT_PRIMARY));
        if let Some((badge_text, badge_color)) = badge {
            pill(ui, badge_text, badge_color);
        }
    });
    if !subtitle.is_empty() {
        ui.label(RichText::new(subtitle).size(12.0).color(TEXT_MUTED));
    }
    ui.add_space(6.0);
}

pub fn nav_button(
    ui: &mut egui::Ui,
    label: &str,
    selected: bool,
    accent: Color32,
) -> egui::Response {
    let desired = Vec2::new(ui.available_width(), 36.0);
    let (rect, resp) = ui.allocate_exact_size(desired, egui::Sense::click());
    if ui.is_rect_visible(rect) {
        let bg = if selected {
            with_alpha(accent, 34)
        } else if resp.hovered() {
            Color32::from_rgb(26, 33, 49)
        } else {
            Color32::TRANSPARENT
        };
        let painter = ui.painter();
        painter.rect_filled(rect, CornerRadius::same(8), bg);
        if selected {
            let rail = Rect::from_min_size(
                Pos2::new(rect.left() + 2.0, rect.top() + 7.0),
                Vec2::new(3.0, rect.height() - 14.0),
            );
            painter.rect_filled(rail, CornerRadius::same(2), accent);
        }
        let text_color = if selected {
            Color32::WHITE
        } else if resp.hovered() {
            TEXT_PRIMARY
        } else {
            TEXT_SECONDARY
        };
        let galley = painter.layout_no_wrap(
            label.to_string(),
            egui::FontId::proportional(14.0),
            text_color,
        );
        let text_pos = Pos2::new(rect.left() + 14.0, rect.center().y - galley.size().y * 0.5);
        painter.galley(text_pos, galley, text_color);
    }
    resp
}

pub fn primary_button(
    ui: &mut egui::Ui,
    label: &str,
    accent: Color32,
    min_size: Vec2,
    enabled: bool,
) -> egui::Response {
    let fill = if enabled {
        accent
    } else {
        Color32::from_rgb(42, 50, 68)
    };
    let text_col = if enabled {
        Color32::from_rgb(10, 14, 22)
    } else {
        TEXT_MUTED
    };
    ui.add_enabled(
        enabled,
        egui::Button::new(RichText::new(label).size(14.5).strong().color(text_col))
            .fill(fill)
            .stroke(Stroke::NONE)
            .corner_radius(CornerRadius::same(8))
            .min_size(min_size),
    )
}

pub fn secondary_button(
    ui: &mut egui::Ui,
    label: &str,
    min_size: Vec2,
    enabled: bool,
) -> egui::Response {
    ui.add_enabled(
        enabled,
        egui::Button::new(RichText::new(label).size(13.5).color(if enabled {
            TEXT_PRIMARY
        } else {
            TEXT_MUTED
        }))
        .fill(BG_CARD_ALT)
        .stroke(Stroke::new(1.0_f32, BORDER_STRONG))
        .corner_radius(CornerRadius::same(8))
        .min_size(min_size),
    )
}

pub fn setting_row(
    ui: &mut egui::Ui,
    title: &str,
    description: &str,
    control: impl FnOnce(&mut egui::Ui),
) {
    ui.add_space(2.0);
    let label_max_w = (ui.available_width() * 0.52).clamp(200.0, 460.0);
    ui.horizontal(|ui| {
        ui.vertical(|ui| {
            ui.set_max_width(label_max_w);
            ui.label(RichText::new(title).size(13.5).strong().color(TEXT_PRIMARY));
            if !description.is_empty() {
                ui.label(RichText::new(description).size(11.5).color(TEXT_MUTED));
            }
        });
        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
            control(ui);
        });
    });
    ui.add_space(2.0);
}

pub fn kpi_tile(
    ui: &mut egui::Ui,
    label: &str,
    value: &str,
    sub: &str,
    value_color: Color32,
) {
    egui::Frame::new()
        .fill(BG_CARD_ALT)
        .stroke(Stroke::new(1.0_f32, BORDER_SUBTLE))
        .corner_radius(CornerRadius::same(10))
        .inner_margin(Margin::symmetric(14, 12))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new(label.to_uppercase()).size(10.5).strong().color(TEXT_MUTED));
            ui.add_space(2.0);
            ui.label(RichText::new(value).size(22.0).monospace().strong().color(value_color));
            ui.label(RichText::new(sub).size(11.5).color(TEXT_SECONDARY));
        });
}

pub fn draw_area_chart(
    ui: &mut egui::Ui,
    title: &str,
    unit: &str,
    data: &VecDeque<f64>,
    color: Color32,
    target_line: Option<(f64, &str)>,
) {
    card(ui, |ui| {
        ui.horizontal(|ui| {
            ui.label(RichText::new(title).size(14.0).strong().color(TEXT_PRIMARY));
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if data.len() >= 2 {
                    let min_v = data.iter().copied().fold(f64::INFINITY, f64::min);
                    let max_v = data.iter().copied().fold(f64::NEG_INFINITY, f64::max);
                    let avg_v = data.iter().sum::<f64>() / data.len() as f64;
                    ui.label(
                        RichText::new(format!(
                            "min {min_v:.2}{unit}   avg {avg_v:.2}{unit}   max {max_v:.2}{unit}"
                        ))
                        .monospace()
                        .size(11.5)
                        .color(TEXT_SECONDARY),
                    );
                } else {
                    ui.label(RichText::new("waiting for samples").size(11.5).color(TEXT_MUTED));
                }
            });
        });
        ui.add_space(6.0);

        let desired = Vec2::new(ui.available_width().max(260.0), 112.0);
        let (rect, _) = ui.allocate_exact_size(desired, egui::Sense::hover());
        let painter = ui.painter_at(rect);
        painter.rect_filled(rect, CornerRadius::same(8), BG_TERMINAL);
        painter.rect_stroke(
            rect,
            CornerRadius::same(8),
            Stroke::new(1.0_f32, BORDER_SUBTLE),
            StrokeKind::Inside,
        );

        let pad = 10.0;
        let inner = Rect::from_min_max(
            Pos2::new(rect.left() + pad, rect.top() + pad),
            Pos2::new(rect.right() - pad, rect.bottom() - pad),
        );

        // Horizontal subtle guide lines
        for step in 1..4 {
            let y = inner.top() + inner.height() * (step as f32 / 4.0);
            painter.line_segment(
                [Pos2::new(inner.left(), y), Pos2::new(inner.right(), y)],
                Stroke::new(1.0_f32, Color32::from_rgba_unmultiplied(60, 74, 104, 65)),
            );
        }

        if data.len() < 2 {
            return;
        }

        let mut min_v = data.iter().copied().fold(f64::INFINITY, f64::min);
        let mut max_v = data.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        if let Some((ref_val, _)) = target_line {
            min_v = min_v.min(ref_val * 0.9);
            max_v = max_v.max(ref_val * 1.1);
        }
        let span = (max_v - min_v).max(0.5);

        if let Some((ref_val, ref_label)) = target_line {
            let norm = ((ref_val - min_v) / span) as f32;
            let y = inner.bottom() - norm * inner.height();
            painter.line_segment(
                [Pos2::new(inner.left(), y), Pos2::new(inner.right(), y)],
                Stroke::new(1.0_f32, with_alpha(STATUS_OK, 130)),
            );
            painter.text(
                Pos2::new(inner.left() + 4.0, (y - 13.0).max(inner.top())),
                egui::Align2::LEFT_TOP,
                ref_label,
                egui::FontId::monospace(10.0),
                with_alpha(STATUS_OK, 200),
            );
        }

        let step_x = inner.width() / (data.len() - 1) as f32;
        let fill_color = with_alpha(color, 34);
        let mut prev: Option<Pos2> = None;
        for (i, &val) in data.iter().enumerate() {
            let x = inner.left() + i as f32 * step_x;
            let norm = ((val - min_v) / span) as f32;
            let y = inner.bottom() - norm * inner.height();
            let pt = Pos2::new(x, y);
            if let Some(p0) = prev {
                let quad = vec![
                    p0,
                    pt,
                    Pos2::new(pt.x, inner.bottom()),
                    Pos2::new(p0.x, inner.bottom()),
                ];
                painter.add(Shape::convex_polygon(quad, fill_color, Stroke::NONE));
                painter.line_segment([p0, pt], Stroke::new(2.0_f32, color));
            }
            prev = Some(pt);
        }
    });
}
