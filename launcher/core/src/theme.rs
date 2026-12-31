//! DopamineBH Studio look, aligned on Brawlhalla's menus (issue #22): arena-blue background,
//! slanted white / yellow / cyan plates, hard drop shadows, cut-corner panels and heavy
//! uppercase titles.
//!
//! Text uses Bespoke Sans Bold and Extrabold. Its license (ITF Free Font License) forbids
//! shipping the files in this repository, so `dopamine.py setup` fetches them from Fontshare
//! into `.tools/fonts/bespoke-sans` and [`load_local_assets`] reads them at startup. Nunito
//! (SIL OFL, bundled under `assets/fonts`) stands in until then. The arena background art is
//! press-kit material: it is read from the ignored `ui-assets/` folder when present, and a
//! drawn gradient replaces it otherwise.

use eframe::egui::{
    self, epaint::Mesh, Color32, CornerRadius, FontFamily, FontId, Margin, Pos2, Rect, RichText,
    Sense, Shape, Stroke, StrokeKind, TextStyle, Vec2,
};
use std::path::Path;
use std::sync::Arc;

// Palette (issue #22 style guide).
pub const ARENA: Color32 = Color32::from_rgb(0x14, 0x68, 0xC2);
pub const NIGHT: Color32 = Color32::from_rgb(0x09, 0x3A, 0x7C);
pub const PANEL: Color32 = Color32::from_rgb(0x0B, 0x2F, 0x63);
pub const PANEL_TOP: Color32 = Color32::from_rgb(0x10, 0x40, 0x88);
pub const PANEL_BOTTOM: Color32 = Color32::from_rgb(0x09, 0x28, 0x5E);
pub const CONSOLE: Color32 = Color32::from_rgb(0x06, 0x16, 0x33);
pub const CYAN: Color32 = Color32::from_rgb(0x3E, 0xF0, 0xCF);
pub const PINK: Color32 = Color32::from_rgb(0xFF, 0x3E, 0x9A);
pub const YELLOW: Color32 = Color32::from_rgb(0xFF, 0xD2, 0x1F);
pub const ORANGE: Color32 = Color32::from_rgb(0xFF, 0x8C, 0x1A);
pub const TEAM_RED: Color32 = Color32::from_rgb(0xF2, 0x26, 0x4B);
pub const TEAM_BLUE: Color32 = Color32::from_rgb(0x3B, 0xA0, 0xFF);
pub const INK: Color32 = Color32::from_rgb(0x0B, 0x25, 0x52);
pub const CAPTION: Color32 = Color32::from_rgb(0xA9, 0xC6, 0xF0);
pub const SOFT: Color32 = Color32::from_rgb(0xD6, 0xE6, 0xFF);
pub const DIM: Color32 = Color32::from_rgb(0x7F, 0x96, 0xBD);
pub const KEY_FACE: Color32 = Color32::from_rgb(0xE6, 0xEB, 0xF3);
pub const KEY_EDGE: Color32 = Color32::from_rgb(0xA3, 0xAF, 0xC4);
pub const SHADOW: Color32 = Color32::from_rgba_premultiplied(2, 11, 29, 140);
pub const EDGE: Color32 = Color32::from_rgba_premultiplied(35, 52, 72, 72);

// Names kept for the pages and the OS crates; they now map onto the palette above.
pub const BG_CANVAS: Color32 = ARENA;
pub const BG_SIDEBAR: Color32 = NIGHT;
pub const BG_CARD: Color32 = PANEL;
pub const BG_CARD_ALT: Color32 = Color32::from_rgb(0x0A, 0x2A, 0x5C);
pub const BG_INPUT: Color32 = CONSOLE;
pub const BG_TERMINAL: Color32 = CONSOLE;

pub const BORDER_SUBTLE: Color32 = Color32::from_rgba_premultiplied(35, 52, 72, 72);
pub const BORDER_STRONG: Color32 = Color32::from_rgba_premultiplied(54, 81, 112, 112);

pub const TEXT_PRIMARY: Color32 = Color32::WHITE;
pub const TEXT_SECONDARY: Color32 = CAPTION;
pub const TEXT_MUTED: Color32 = Color32::from_rgb(0x95, 0xAE, 0xD8);

pub const STATUS_OK: Color32 = CYAN;
pub const STATUS_WARN: Color32 = ORANGE;
pub const STATUS_ERR: Color32 = TEAM_RED;

const HEAVY: &str = "heavy";
const PLATE_SHADOW: f32 = 4.0;

pub fn with_alpha(c: Color32, alpha: u8) -> Color32 {
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha)
}

/// Font for titles, buttons and big numbers (Nunito Black).
pub fn heavy_font(size: f32) -> FontId {
    FontId::new(size, FontFamily::Name(HEAVY.into()))
}

/// Heavy uppercase text, as the game writes titles and buttons.
pub fn heavy(text: &str, size: f32) -> RichText {
    RichText::new(text.to_uppercase())
        .family(FontFamily::Name(HEAVY.into()))
        .size(size)
}

/// Readable text colour on top of `fill`: ink on light colours, white on dark ones.
fn text_on(fill: Color32) -> Color32 {
    let l = 0.299 * fill.r() as f32 + 0.587 * fill.g() as f32 + 0.114 * fill.b() as f32;
    if l > 140.0 {
        INK
    } else {
        Color32::WHITE
    }
}

/// Bespoke Sans files fetched by `dopamine.py setup`, relative to the workspace root.
pub const BRAND_FONT_DIR: &str = ".tools/fonts/bespoke-sans";
/// Local, never committed UI art (`background.png`), relative to the workspace root.
pub const UI_ASSETS_DIR: &str = "ui-assets";

const BG_TEXTURE_ID: &str = "studio-background-art";

/// Body text in Bespoke Sans Bold, titles in Bespoke Sans Extrabold when `brand` holds them
/// (bold, extrabold); the bundled Nunito weights come next as the fallback.
fn install_fonts(ctx: &egui::Context, brand: Option<(Vec<u8>, Vec<u8>)>) {
    let mut fonts = egui::FontDefinitions::default();
    fonts.font_data.insert(
        "nunito-bold".into(),
        Arc::new(egui::FontData::from_static(include_bytes!(
            "../assets/fonts/Nunito-Bold.ttf"
        ))),
    );
    fonts.font_data.insert(
        "nunito-black".into(),
        Arc::new(egui::FontData::from_static(include_bytes!(
            "../assets/fonts/Nunito-Black.ttf"
        ))),
    );
    let mut body = Vec::new();
    let mut titles = Vec::new();
    if let Some((bold, extrabold)) = brand {
        fonts.font_data.insert(
            "bespoke-bold".into(),
            Arc::new(egui::FontData::from_owned(bold)),
        );
        fonts.font_data.insert(
            "bespoke-extrabold".into(),
            Arc::new(egui::FontData::from_owned(extrabold)),
        );
        body.push("bespoke-bold".to_string());
        titles.push("bespoke-extrabold".to_string());
    }
    let fallback = fonts
        .families
        .get(&FontFamily::Proportional)
        .cloned()
        .unwrap_or_default();
    body.push("nunito-bold".to_string());
    body.extend(fallback.iter().cloned());
    titles.extend(["nunito-black".to_string(), "nunito-bold".to_string()]);
    titles.extend(fallback.iter().cloned());
    fonts.families.insert(FontFamily::Proportional, body);
    fonts
        .families
        .insert(FontFamily::Name(HEAVY.into()), titles);
    ctx.set_fonts(fonts);
}

/// Decodes a PNG into an egui image (8-bit RGB / RGBA / grey; palettes are expanded).
pub fn decode_png(bytes: &[u8]) -> Option<egui::ColorImage> {
    let mut decoder = png::Decoder::new(std::io::Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::normalize_to_color8());
    let mut reader = decoder.read_info().ok()?;
    let mut buf = vec![0; reader.output_buffer_size()?];
    let info = reader.next_frame(&mut buf).ok()?;
    let (w, h) = (info.width as usize, info.height as usize);
    let byte_len = info.buffer_size();
    let expected = w.checked_mul(h)?.checked_mul(4)?;
    match info.color_type {
        png::ColorType::Rgba => {
            buf.truncate(byte_len);
            (buf.len() == expected).then(|| egui::ColorImage::from_rgba_unmultiplied([w, h], &buf))
        }
        png::ColorType::Rgb => {
            let mut rgba = Vec::with_capacity(expected);
            for c in buf[..byte_len].as_chunks::<3>().0 {
                rgba.extend_from_slice(&[c[0], c[1], c[2], 255]);
            }
            (rgba.len() == expected)
                .then(|| egui::ColorImage::from_rgba_unmultiplied([w, h], &rgba))
        }
        png::ColorType::GrayscaleAlpha => {
            let mut rgba = Vec::with_capacity(expected);
            for c in buf[..byte_len].as_chunks::<2>().0 {
                rgba.extend_from_slice(&[c[0], c[0], c[0], c[1]]);
            }
            (rgba.len() == expected)
                .then(|| egui::ColorImage::from_rgba_unmultiplied([w, h], &rgba))
        }
        png::ColorType::Grayscale => {
            let mut rgba = Vec::with_capacity(expected);
            for &g in &buf[..byte_len] {
                rgba.extend_from_slice(&[g, g, g, 255]);
            }
            (rgba.len() == expected)
                .then(|| egui::ColorImage::from_rgba_unmultiplied([w, h], &rgba))
        }
        png::ColorType::Indexed => None,
    }
}

/// What [`load_local_assets`] found under the workspace root.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct LocalAssets {
    pub brand_font: bool,
    pub background: bool,
}

fn load_brand_fonts(search_roots: &[&Path]) -> Option<(Vec<u8>, Vec<u8>)> {
    for root in search_roots {
        let fonts = root.join(BRAND_FONT_DIR);
        if let (Ok(bold), Ok(extrabold)) = (
            std::fs::read(fonts.join("BespokeSans-Bold.otf")),
            std::fs::read(fonts.join("BespokeSans-Extrabold.otf")),
        ) {
            return Some((bold, extrabold));
        }
    }
    None
}

fn load_background_art(ctx: &egui::Context, search_roots: &[&Path]) -> bool {
    for root in search_roots {
        let art = root.join(UI_ASSETS_DIR).join("background.png");
        if let Some(image) = std::fs::read(art).ok().and_then(|b| decode_png(&b)) {
            let texture = ctx.load_texture(BG_TEXTURE_ID, image, egui::TextureOptions::LINEAR);
            ctx.data_mut(|d| d.insert_temp(egui::Id::new(BG_TEXTURE_ID), texture));
            return true;
        }
    }
    false
}

/// Loads the optional local assets from `data_root`, falling back to `app_root`:
/// Bespoke Sans from [`BRAND_FONT_DIR`] and the background art from [`UI_ASSETS_DIR`].
/// Call after [`apply_theme`]; anything missing keeps the fallback.
pub fn load_local_assets_from(
    ctx: &egui::Context,
    data_root: &Path,
    app_root: &Path,
) -> LocalAssets {
    let search_roots: &[&Path] = if data_root == app_root {
        &[data_root]
    } else {
        &[data_root, app_root]
    };
    let brand = load_brand_fonts(search_roots);
    let brand_font = brand.is_some();
    if brand.is_some() {
        install_fonts(ctx, brand);
    }
    let background = load_background_art(ctx, search_roots);
    LocalAssets {
        brand_font,
        background,
    }
}

/// Loads local assets and applies the Studio theme in a single `install_fonts` pass.
pub fn apply_theme_with_assets(
    ctx: &egui::Context,
    accent: Color32,
    data_root: &Path,
    app_root: &Path,
) -> LocalAssets {
    let search_roots: &[&Path] = if data_root == app_root {
        &[data_root]
    } else {
        &[data_root, app_root]
    };
    let brand = load_brand_fonts(search_roots);
    let brand_font = brand.is_some();
    install_fonts(ctx, brand);
    apply_theme_style(ctx, accent);
    let background = load_background_art(ctx, search_roots);
    LocalAssets {
        brand_font,
        background,
    }
}

/// Loads the optional local assets: Bespoke Sans from [`BRAND_FONT_DIR`] and the background
/// art from [`UI_ASSETS_DIR`]. Call after [`apply_theme`]; anything missing keeps the fallback.
pub fn load_local_assets(ctx: &egui::Context, root: &Path) -> LocalAssets {
    load_local_assets_from(ctx, root, root)
}

pub fn apply_theme(ctx: &egui::Context, accent: Color32) {
    install_fonts(ctx, None);
    apply_theme_style(ctx, accent);
}

fn apply_theme_style(ctx: &egui::Context, accent: Color32) {
    let mut style = (*ctx.style()).clone();
    style.spacing.item_spacing = Vec2::new(10.0, 8.0);
    style.spacing.button_padding = Vec2::new(14.0, 7.0);
    style.spacing.window_margin = Margin::same(16);
    style.spacing.combo_width = 220.0;
    style.spacing.slider_width = 200.0;
    style.spacing.interact_size.y = 30.0;
    style.text_styles = [
        (
            TextStyle::Heading,
            FontId::new(22.0, FontFamily::Name(HEAVY.into())),
        ),
        (TextStyle::Body, FontId::new(13.5, FontFamily::Proportional)),
        (
            TextStyle::Button,
            FontId::new(13.5, FontFamily::Proportional),
        ),
        (
            TextStyle::Small,
            FontId::new(11.0, FontFamily::Proportional),
        ),
        (
            TextStyle::Monospace,
            FontId::new(12.0, FontFamily::Monospace),
        ),
    ]
    .into();

    let mut v = egui::Visuals::dark();
    v.override_text_color = None;
    v.panel_fill = Color32::TRANSPARENT;
    v.window_fill = PANEL;
    v.extreme_bg_color = CONSOLE;
    v.faint_bg_color = BG_CARD_ALT;
    v.code_bg_color = CONSOLE;
    v.hyperlink_color = accent;
    v.warn_fg_color = STATUS_WARN;
    v.error_fg_color = STATUS_ERR;
    v.window_shadow = egui::Shadow {
        offset: [5, 5],
        blur: 0,
        spread: 0,
        color: SHADOW,
    };
    v.popup_shadow = v.window_shadow;

    v.selection.bg_fill = with_alpha(CYAN, 70);
    v.selection.stroke = Stroke::new(1.2_f32, CYAN);
    v.text_cursor.stroke = Stroke::new(2.0_f32, CYAN);
    v.slider_trailing_fill = true;

    let sharp = CornerRadius::same(0);
    v.widgets.noninteractive.bg_fill = PANEL;
    v.widgets.noninteractive.weak_bg_fill = PANEL;
    v.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, EDGE);
    v.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
    v.widgets.noninteractive.corner_radius = sharp;

    v.widgets.inactive.bg_fill = CONSOLE;
    v.widgets.inactive.weak_bg_fill = BG_CARD_ALT;
    v.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, BORDER_STRONG);
    v.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, TEXT_PRIMARY);
    v.widgets.inactive.corner_radius = sharp;

    let hover = Color32::from_rgb(0x15, 0x47, 0x8A);
    v.widgets.hovered.bg_fill = hover;
    v.widgets.hovered.weak_bg_fill = hover;
    v.widgets.hovered.bg_stroke = Stroke::new(1.2_f32, CYAN);
    v.widgets.hovered.fg_stroke = Stroke::new(1.4_f32, Color32::WHITE);
    v.widgets.hovered.corner_radius = sharp;
    v.widgets.hovered.expansion = 0.0;

    v.widgets.active.bg_fill = CYAN;
    v.widgets.active.weak_bg_fill = CYAN;
    v.widgets.active.bg_stroke = Stroke::new(1.2_f32, CYAN);
    v.widgets.active.fg_stroke = Stroke::new(1.4_f32, INK);
    v.widgets.active.corner_radius = sharp;
    v.widgets.active.expansion = 0.0;

    v.widgets.open.bg_fill = hover;
    v.widgets.open.weak_bg_fill = hover;
    v.widgets.open.bg_stroke = Stroke::new(1.2_f32, CYAN);
    v.widgets.open.fg_stroke = Stroke::new(1.2_f32, Color32::WHITE);
    v.widgets.open.corner_radius = sharp;

    v.window_corner_radius = sharp;
    v.window_stroke = Stroke::new(1.0_f32, BORDER_STRONG);
    v.menu_corner_radius = sharp;

    style.visuals = v;
    ctx.set_style(style);
}

// ---------------------------------------------------------------------- shapes

/// Parallelogram: top-left and bottom-right corners pulled in by `cut`.
pub fn slant_points(rect: Rect, cut: f32) -> Vec<Pos2> {
    vec![
        Pos2::new(rect.left() + cut, rect.top()),
        rect.right_top(),
        Pos2::new(rect.right() - cut, rect.bottom()),
        rect.left_bottom(),
    ]
}

/// Slanted plate with a hard drop shadow.
pub fn plate(fill: Color32, rect: Rect, cut: f32, shadow: f32) -> Shape {
    let mut shapes = Vec::with_capacity(2);
    if shadow > 0.0 {
        shapes.push(Shape::convex_polygon(
            slant_points(rect.translate(Vec2::splat(shadow)), cut),
            SHADOW,
            Stroke::NONE,
        ));
    }
    shapes.push(Shape::convex_polygon(
        slant_points(rect, cut),
        fill,
        Stroke::NONE,
    ));
    Shape::Vec(shapes)
}

/// Polygon with the top-right and bottom-left corners cut at 45°.
pub fn cut_points(rect: Rect, cut: f32) -> Vec<Pos2> {
    vec![
        rect.left_top(),
        Pos2::new(rect.right() - cut, rect.top()),
        Pos2::new(rect.right(), rect.top() + cut),
        rect.right_bottom(),
        Pos2::new(rect.left() + cut, rect.bottom()),
        Pos2::new(rect.left(), rect.bottom() - cut),
    ]
}

fn lerp_color(a: Color32, b: Color32, t: f32) -> Color32 {
    let t = t.clamp(0.0, 1.0);
    let mix = |x: u8, y: u8| (x as f32 + (y as f32 - x as f32) * t).round() as u8;
    Color32::from_rgba_premultiplied(
        mix(a.r(), b.r()),
        mix(a.g(), b.g()),
        mix(a.b(), b.b()),
        mix(a.a(), b.a()),
    )
}

/// Convex polygon filled with a vertical gradient (top colour to bottom colour).
fn gradient_polygon(points: &[Pos2], top: Color32, bottom: Color32) -> Shape {
    let (min_y, max_y) = points
        .iter()
        .fold((f32::INFINITY, f32::NEG_INFINITY), |(a, b), p| {
            (a.min(p.y), b.max(p.y))
        });
    let span = (max_y - min_y).max(1.0);
    let mut mesh = Mesh::default();
    for p in points {
        mesh.colored_vertex(*p, lerp_color(top, bottom, (p.y - min_y) / span));
    }
    for i in 1..points.len().saturating_sub(1) {
        mesh.add_triangle(0, i as u32, i as u32 + 1);
    }
    Shape::mesh(mesh)
}

/// Main panel: blue vertical gradient, thin light edge, two cut corners and a hard shadow.
pub fn panel_shape(rect: Rect, cut: f32, shadow: f32) -> Shape {
    let mut shapes = Vec::with_capacity(3);
    if shadow > 0.0 {
        shapes.push(Shape::convex_polygon(
            cut_points(rect.translate(Vec2::splat(shadow)), cut),
            SHADOW,
            Stroke::NONE,
        ));
    }
    let pts = cut_points(rect, cut);
    shapes.push(gradient_polygon(&pts, PANEL_TOP, PANEL_BOTTOM));
    shapes.push(Shape::closed_line(pts, Stroke::new(1.5_f32, EDGE)));
    Shape::Vec(shapes)
}

/// Full-window background: the local arena art scaled to cover the window when it was loaded,
/// otherwise a drawn arena-blue to teal gradient with darker top and bottom edges.
pub fn paint_background(ctx: &egui::Context) {
    let r = ctx.screen_rect();
    let painter = ctx.layer_painter(egui::LayerId::background());
    let art: Option<egui::TextureHandle> = ctx.data(|d| d.get_temp(egui::Id::new(BG_TEXTURE_ID)));
    if let Some(texture) = art {
        let [tw, th] = texture.size();
        let (image_aspect, screen_aspect) = (tw as f32 / th.max(1) as f32, r.aspect_ratio());
        // Cover: crop the image's sides or top and bottom, keep it centred.
        let uv = if screen_aspect > image_aspect {
            let v = image_aspect / screen_aspect;
            Rect::from_min_max(Pos2::new(0.0, 0.5 - v * 0.5), Pos2::new(1.0, 0.5 + v * 0.5))
        } else {
            let u = screen_aspect / image_aspect;
            Rect::from_min_max(Pos2::new(0.5 - u * 0.5, 0.0), Pos2::new(0.5 + u * 0.5, 1.0))
        };
        painter.image(texture.id(), r, uv, Color32::WHITE);
        return;
    }
    let mut mesh = Mesh::default();
    mesh.colored_vertex(r.left_top(), Color32::from_rgb(0x0A, 0x4F, 0xA8));
    mesh.colored_vertex(r.right_top(), Color32::from_rgb(0x0F, 0x8F, 0xC4));
    mesh.colored_vertex(r.right_bottom(), Color32::from_rgb(0x1C, 0xC4, 0xC6));
    mesh.colored_vertex(r.left_bottom(), ARENA);
    mesh.add_triangle(0, 1, 2);
    mesh.add_triangle(0, 2, 3);
    painter.add(Shape::mesh(mesh));
    let band = r.height() * 0.35;
    let shade = with_alpha(NIGHT, 90);
    painter.add(gradient_polygon(
        &[
            r.left_top(),
            r.right_top(),
            Pos2::new(r.right(), r.top() + band),
            Pos2::new(r.left(), r.top() + band),
        ],
        shade,
        Color32::TRANSPARENT,
    ));
    painter.add(gradient_polygon(
        &[
            Pos2::new(r.left(), r.bottom() - band),
            Pos2::new(r.right(), r.bottom() - band),
            r.right_bottom(),
            r.left_bottom(),
        ],
        Color32::TRANSPARENT,
        with_alpha(NIGHT, 60),
    ));
}

// ---------------------------------------------------------------------- containers

/// Cut-corner gradient panel around `add_contents`, sized to the content.
pub fn panel(ui: &mut egui::Ui, margin: i8, cut: f32, add_contents: impl FnOnce(&mut egui::Ui)) {
    let bg = ui.painter().add(Shape::Noop);
    let resp = egui::Frame::new()
        .inner_margin(Margin::same(margin))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            add_contents(ui);
        });
    ui.painter()
        .set(bg, panel_shape(resp.response.rect, cut, PLATE_SHADOW));
}

pub fn card(ui: &mut egui::Ui, add_contents: impl FnOnce(&mut egui::Ui)) {
    panel(ui, 18, 16.0, add_contents);
}

/// Same panel as `card`; the accent is the game's cyan everywhere now.
pub fn accent_card(ui: &mut egui::Ui, _accent: Color32, add_contents: impl FnOnce(&mut egui::Ui)) {
    panel(ui, 18, 16.0, add_contents);
}

/// Dark console well for logs and charts.
pub fn console_frame(ui: &mut egui::Ui, add_contents: impl FnOnce(&mut egui::Ui)) {
    egui::Frame::new()
        .fill(CONSOLE)
        .stroke(Stroke::new(1.5_f32, with_alpha(CAPTION, 70)))
        .inner_margin(Margin::same(12))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            add_contents(ui);
        });
}

// ---------------------------------------------------------------------- chips and headers

/// Paints `galley` at `pos` over a hard drop shadow of the same text in `shadow`, moved by
/// `offset`. The galley keeps the colour it was laid out with; the shadow pass has to override
/// it, since [`egui::Painter::galley`] only uses its colour argument for placeholder text, and a
/// shadow painted that way comes out in the text colour, as a second copy of the title.
fn shadowed_galley(
    p: &egui::Painter,
    pos: Pos2,
    galley: Arc<egui::Galley>,
    offset: Vec2,
    shadow: Color32,
) {
    p.galley_with_override_text_color(pos + offset, galley.clone(), shadow);
    p.galley(pos, galley, Color32::WHITE);
}

fn chip(ui: &mut egui::Ui, text: &str, fill: Color32, dot: bool, size: f32) -> egui::Response {
    let fg = text_on(fill);
    let galley = ui
        .painter()
        .layout_no_wrap(text.to_uppercase(), heavy_font(size), fg);
    let h = size + 10.0;
    let cut = h * 0.25;
    let left = if dot { h * 0.85 } else { h * 0.5 };
    let w = left + galley.size().x + h * 0.55;
    let (rect, resp) = ui.allocate_exact_size(Vec2::new(w, h), Sense::hover());
    if ui.is_rect_visible(rect) {
        let p = ui.painter();
        p.add(Shape::convex_polygon(
            slant_points(rect, cut),
            fill,
            Stroke::NONE,
        ));
        if dot {
            p.circle_filled(
                Pos2::new(rect.left() + h * 0.48, rect.center().y),
                h * 0.15,
                fg,
            );
        }
        p.galley(
            Pos2::new(rect.left() + left, rect.center().y - galley.size().y * 0.5),
            galley,
            fg,
        );
    }
    resp
}

/// Slanted status chip, text in ink or white depending on the colour.
pub fn pill(ui: &mut egui::Ui, text: &str, color: Color32) {
    chip(ui, text, color, false, 11.0);
}

pub fn status_dot_pill(ui: &mut egui::Ui, text: &str, color: Color32) {
    chip(ui, text, color, true, 11.5);
}

/// Dark slanted badge with cyan text (OS edition under the logo).
pub fn dark_badge(ui: &mut egui::Ui, text: &str) {
    let galley = ui
        .painter()
        .layout_no_wrap(text.to_uppercase(), heavy_font(11.0), CYAN);
    let h = 22.0;
    let w = galley.size().x + 26.0;
    let (rect, _) = ui.allocate_exact_size(Vec2::new(w, h), Sense::hover());
    let p = ui.painter();
    p.add(Shape::convex_polygon(
        slant_points(rect, 6.0),
        with_alpha(CONSOLE, 200),
        Stroke::NONE,
    ));
    p.galley(
        Pos2::new(rect.left() + 13.0, rect.center().y - galley.size().y * 0.5),
        galley,
        CYAN,
    );
}

/// "DOPAMINE [BH]" logo with the edition badge.
pub fn brand(ui: &mut egui::Ui, edition: &str) {
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 8.0;
        let word = ui
            .painter()
            .layout_no_wrap("DOPAMINE".into(), heavy_font(25.0), Color32::WHITE);
        let bh = ui
            .painter()
            .layout_no_wrap("BH".into(), heavy_font(21.0), INK);
        let h = 34.0;
        let size = Vec2::new(word.size().x + 8.0 + bh.size().x + 24.0, h + 3.0);
        let (rect, _) = ui.allocate_exact_size(size, Sense::hover());
        let p = ui.painter();
        let word_w = word.size().x;
        shadowed_galley(
            p,
            Pos2::new(rect.left(), rect.top() + (h - word.size().y) * 0.5),
            word,
            Vec2::new(2.0, 3.0),
            SHADOW,
        );
        let bx = rect.left() + word_w + 8.0;
        let br = Rect::from_min_size(
            Pos2::new(bx, rect.top() + 2.0),
            Vec2::new(bh.size().x + 22.0, h - 4.0),
        );
        p.add(plate(YELLOW, br, 7.0, 3.0));
        p.galley(
            Pos2::new(br.left() + 11.0, br.center().y - bh.size().y * 0.5),
            bh,
            INK,
        );
    });
    ui.add_space(4.0);
    dark_badge(ui, edition);
}

/// Page title: heavy uppercase with the hard text shadow, then the subtitle.
pub fn page_header(ui: &mut egui::Ui, title: &str, subtitle: &str) {
    let galley =
        ui.painter()
            .layout_no_wrap(title.to_uppercase(), heavy_font(40.0), Color32::WHITE);
    let (rect, _) = ui.allocate_exact_size(galley.size() + Vec2::new(0.0, 4.0), Sense::hover());
    shadowed_galley(
        ui.painter(),
        rect.min,
        galley,
        Vec2::new(0.0, 4.0),
        with_alpha(SHADOW, 115),
    );
    if !subtitle.is_empty() {
        ui.label(RichText::new(subtitle).size(13.5).color(SOFT));
    }
}

pub fn section_header(
    ui: &mut egui::Ui,
    title: &str,
    subtitle: &str,
    badge: Option<(&str, Color32)>,
) {
    ui.horizontal(|ui| {
        ui.label(heavy(title, 19.0).color(CYAN));
        if let Some((badge_text, _)) = badge {
            dark_badge(ui, badge_text);
        }
    });
    if !subtitle.is_empty() {
        ui.label(RichText::new(subtitle).size(12.0).color(CAPTION));
    }
    ui.add_space(6.0);
}

// ---------------------------------------------------------------------- buttons

#[allow(clippy::too_many_arguments)]
fn plate_button(
    ui: &mut egui::Ui,
    label: &str,
    fill: Color32,
    size: f32,
    min_size: Vec2,
    enabled: bool,
    active: bool,
    leading_play: bool,
) -> egui::Response {
    let fg = if enabled { text_on(fill) } else { DIM };
    let galley = ui
        .painter()
        .layout_no_wrap(label.to_uppercase(), heavy_font(size), fg);
    let icon = if leading_play {
        size * 0.75 + 10.0
    } else {
        0.0
    };
    let w = (galley.size().x + icon + 34.0).max(min_size.x);
    let h = (galley.size().y + 12.0).max(min_size.y);
    let sense = if enabled {
        Sense::click()
    } else {
        Sense::hover()
    };
    let (rect, resp) = ui.allocate_exact_size(Vec2::new(w, h), sense);
    if ui.is_rect_visible(rect) {
        let cut = (h * 0.22).min(12.0);
        let p = ui.painter();
        if !enabled {
            p.add(Shape::convex_polygon(
                slant_points(rect, cut),
                with_alpha(CONSOLE, 190),
                Stroke::NONE,
            ));
        } else if active {
            p.add(Shape::convex_polygon(
                slant_points(rect.translate(Vec2::new(5.0, 4.0)), cut),
                PINK,
                Stroke::NONE,
            ));
            p.add(Shape::convex_polygon(
                slant_points(rect, cut),
                CYAN,
                Stroke::NONE,
            ));
        } else {
            let lift = if resp.hovered() { -1.5 } else { 0.0 };
            let face = if resp.is_pointer_button_down_on() {
                lerp_color(fill, CYAN, 0.35)
            } else {
                fill
            };
            p.add(plate(
                face,
                rect.translate(Vec2::new(0.0, lift)),
                cut,
                PLATE_SHADOW,
            ));
        }
        let text_w = galley.size().x + icon;
        let x = rect.center().x - text_w * 0.5;
        if leading_play {
            let s = size * 0.75;
            let cy = rect.center().y;
            p.add(Shape::convex_polygon(
                vec![
                    Pos2::new(x, cy - s * 0.55),
                    Pos2::new(x + s * 0.8, cy),
                    Pos2::new(x, cy + s * 0.55),
                ],
                fg,
                Stroke::NONE,
            ));
        }
        p.galley(
            Pos2::new(x + icon, rect.center().y - galley.size().y * 0.5),
            galley,
            fg,
        );
    }
    if enabled {
        resp.on_hover_cursor(egui::CursorIcon::PointingHand)
    } else {
        resp
    }
}

/// Main action: yellow plate with ink text (Play, Update).
pub fn primary_button(
    ui: &mut egui::Ui,
    label: &str,
    _accent: Color32,
    min_size: Vec2,
    enabled: bool,
) -> egui::Response {
    let play = label.to_lowercase().starts_with("play");
    plate_button(ui, label, YELLOW, 15.0, min_size, enabled, false, play)
}

/// Secondary action: white plate with ink text.
pub fn secondary_button(
    ui: &mut egui::Ui,
    label: &str,
    min_size: Vec2,
    enabled: bool,
) -> egui::Response {
    plate_button(
        ui,
        label,
        Color32::WHITE,
        12.5,
        min_size,
        enabled,
        false,
        false,
    )
}

/// Destructive action: team-red plate with white text (Uninstall).
pub fn danger_button(
    ui: &mut egui::Ui,
    label: &str,
    min_size: Vec2,
    enabled: bool,
) -> egui::Response {
    plate_button(ui, label, TEAM_RED, 13.5, min_size, enabled, false, false)
}

/// Option chip in a row of presets: white, or cyan with the pink shadow when selected.
pub fn choice_button(ui: &mut egui::Ui, label: &str, selected: bool) -> egui::Response {
    plate_button(
        ui,
        label,
        Color32::WHITE,
        12.5,
        Vec2::new(46.0, 28.0),
        true,
        selected,
        false,
    )
}

/// Sidebar entry: white slanted plate; the current page gets the cyan and pink offsets.
pub fn nav_button(
    ui: &mut egui::Ui,
    label: &str,
    selected: bool,
    _accent: Color32,
) -> egui::Response {
    let h = if selected { 46.0 } else { 38.0 };
    let desired = Vec2::new(ui.available_width(), h);
    let (rect, resp) = ui.allocate_exact_size(desired, Sense::click());
    if ui.is_rect_visible(rect) {
        let p = ui.painter();
        let inner = if selected {
            rect.shrink2(Vec2::new(4.0, 0.0))
        } else {
            rect.shrink2(Vec2::new(16.0, 0.0))
        };
        let cut = 9.0;
        if selected {
            p.add(Shape::convex_polygon(
                slant_points(inner.translate(Vec2::new(-5.0, 4.0)), cut),
                CYAN,
                Stroke::NONE,
            ));
            p.add(Shape::convex_polygon(
                slant_points(inner.translate(Vec2::new(5.0, 4.0)), cut),
                PINK,
                Stroke::NONE,
            ));
            p.add(Shape::convex_polygon(
                slant_points(inner, cut),
                Color32::WHITE,
                Stroke::NONE,
            ));
        } else {
            let face = if resp.hovered() { SOFT } else { Color32::WHITE };
            p.add(plate(face, inner, cut, PLATE_SHADOW));
        }
        let galley = p.layout_no_wrap(
            label.to_uppercase(),
            heavy_font(if selected { 18.0 } else { 15.0 }),
            INK,
        );
        p.galley(
            Pos2::new(
                inner.center().x - galley.size().x * 0.5,
                inner.center().y - galley.size().y * 0.5,
            ),
            galley,
            INK,
        );
    }
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Slanted on/off switch: dark with a grey knob when off, cyan with an ink knob when on.
pub fn toggle(ui: &mut egui::Ui, on: &mut bool) -> egui::Response {
    let size = Vec2::new(50.0, 24.0);
    let (rect, mut resp) = ui.allocate_exact_size(size, Sense::click());
    if resp.clicked() {
        *on = !*on;
        resp.mark_changed();
    }
    if ui.is_rect_visible(rect) {
        let p = ui.painter();
        let cut = 6.0;
        let t = ui.ctx().animate_bool(resp.id, *on);
        let fill = lerp_color(CONSOLE, CYAN, t);
        let stroke = if resp.hovered() {
            CYAN
        } else {
            with_alpha(CAPTION, 110)
        };
        p.add(Shape::convex_polygon(
            slant_points(rect, cut),
            fill,
            Stroke::new(1.5_f32, stroke),
        ));
        let knob_w = 17.0;
        let kx = rect.left() + 5.0 + (rect.width() - knob_w - 10.0) * t;
        let knob = Rect::from_min_size(
            Pos2::new(kx, rect.top() + 4.0),
            Vec2::new(knob_w, rect.height() - 8.0),
        );
        p.add(Shape::convex_polygon(
            slant_points(knob, 4.0),
            lerp_color(DIM, INK, t),
            Stroke::NONE,
        ));
    }
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Dark slanted strip of input hints: a light key cap followed by its action, per item.
/// Painted from one allocation so it reads the same in left-to-right and right-to-left layouts.
pub fn key_hints(ui: &mut egui::Ui, items: &[(&str, &str)]) {
    let painter = ui.painter().clone();
    let parts: Vec<_> = items
        .iter()
        .map(|(key, action)| {
            let k = painter.layout_no_wrap(key.to_uppercase(), heavy_font(11.0), INK);
            let a = painter.layout_no_wrap(action.to_uppercase(), heavy_font(14.0), Color32::WHITE);
            (k, a)
        })
        .collect();
    let h = 34.0;
    let cap_h = 22.0;
    let gap = 22.0;
    let mut w = 28.0;
    for (i, (k, a)) in parts.iter().enumerate() {
        if i > 0 {
            w += gap;
        }
        w += (k.size().x + 12.0).max(26.0) + 7.0 + a.size().x;
    }
    let (rect, _) = ui.allocate_exact_size(Vec2::new(w, h), Sense::hover());
    if !ui.is_rect_visible(rect) {
        return;
    }
    painter.add(Shape::convex_polygon(
        slant_points(rect, 8.0),
        with_alpha(CONSOLE, 200),
        Stroke::NONE,
    ));
    let mut x = rect.left() + 16.0;
    for (i, (k, a)) in parts.into_iter().enumerate() {
        if i > 0 {
            x += gap;
        }
        let cap_w = (k.size().x + 12.0).max(26.0);
        let cap = Rect::from_min_size(
            Pos2::new(x, rect.center().y - cap_h * 0.5),
            Vec2::new(cap_w, cap_h),
        );
        painter.rect_filled(cap, CornerRadius::same(4), KEY_EDGE);
        painter.rect_filled(
            Rect::from_min_size(cap.min, cap.size() - Vec2::new(0.0, 3.0)),
            CornerRadius::same(4),
            KEY_FACE,
        );
        painter.galley(
            Pos2::new(
                cap.center().x - k.size().x * 0.5,
                cap.top() + (cap_h - 3.0 - k.size().y) * 0.5,
            ),
            k,
            INK,
        );
        x += cap_w + 7.0;
        let aw = a.size().x;
        painter.galley(
            Pos2::new(x, rect.center().y - a.size().y * 0.5),
            a,
            Color32::WHITE,
        );
        x += aw;
    }
}

/// Dark slanted chips in monospace for build metadata (patch, OS, build time, SWF hash).
pub fn meta_chips(ui: &mut egui::Ui, items: &[String]) {
    ui.horizontal_wrapped(|ui| {
        ui.spacing_mut().item_spacing = Vec2::new(6.0, 6.0);
        for item in items {
            let galley =
                ui.painter()
                    .layout_no_wrap(item.clone(), FontId::monospace(12.0), Color32::WHITE);
            let size = Vec2::new(galley.size().x + 26.0, 24.0);
            let (rect, _) = ui.allocate_exact_size(size, Sense::hover());
            let p = ui.painter();
            p.add(Shape::convex_polygon(
                slant_points(rect, 6.0),
                with_alpha(CONSOLE, 190),
                Stroke::NONE,
            ));
            p.galley(
                Pos2::new(rect.left() + 13.0, rect.center().y - galley.size().y * 0.5),
                galley,
                Color32::WHITE,
            );
        }
    });
}

/// Dark monospace text field, used for paths and raw arguments.
pub fn dark_input(edit: egui::TextEdit<'_>) -> egui::TextEdit<'_> {
    edit.background_color(CONSOLE)
        .text_color(Color32::WHITE)
        .font(TextStyle::Monospace)
}

/// Light controls for setting rows: white combo boxes, drag values and sliders with ink text,
/// as the game draws its option pickers. Popups keep the dark global style.
pub fn light_controls(v: &mut egui::Visuals) {
    v.extreme_bg_color = Color32::WHITE;
    let w = &mut v.widgets;
    w.inactive.weak_bg_fill = Color32::WHITE;
    w.inactive.bg_fill = Color32::WHITE;
    w.inactive.bg_stroke = Stroke::NONE;
    w.inactive.fg_stroke = Stroke::new(1.4_f32, INK);
    w.hovered.weak_bg_fill = SOFT;
    w.hovered.bg_fill = SOFT;
    w.hovered.bg_stroke = Stroke::new(1.5_f32, CYAN);
    w.hovered.fg_stroke = Stroke::new(1.4_f32, INK);
    w.open.weak_bg_fill = SOFT;
    w.open.bg_fill = SOFT;
    w.open.fg_stroke = Stroke::new(1.4_f32, INK);
}

/// Thin dark rail along the right edge of the sidebar.
pub fn sidebar_rail(ui: &egui::Ui, top: f32) {
    let full = ui.max_rect();
    let x = full.right() + 12.0;
    let rect = Rect::from_min_max(Pos2::new(x, top), Pos2::new(x + 7.0, full.bottom() - 6.0));
    ui.painter().add(Shape::convex_polygon(
        slant_points(rect, 0.0),
        with_alpha(NIGHT, 190),
        Stroke::NONE,
    ));
}

// ---------------------------------------------------------------------- rows and tiles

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
            ui.label(heavy(title, 15.0).color(Color32::WHITE));
            if !description.is_empty() {
                ui.label(RichText::new(description).size(12.0).color(CAPTION));
            }
        });
        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
            light_controls(ui.visuals_mut());
            control(ui);
        });
    });
    ui.add_space(2.0);
}

pub fn kpi_tile(ui: &mut egui::Ui, label: &str, value: &str, sub: &str, value_color: Color32) {
    panel(ui, 14, 12.0, |ui| {
        ui.label(heavy(label, 11.5).color(CAPTION));
        ui.add_space(2.0);
        ui.label(
            RichText::new(value)
                .family(FontFamily::Name(HEAVY.into()))
                .size(26.0)
                .color(value_color),
        );
        ui.label(RichText::new(sub).monospace().size(11.5).color(SOFT));
    });
}

pub fn draw_area_chart<I>(
    ui: &mut egui::Ui,
    title: &str,
    unit: &str,
    data: I,
    color: Color32,
    target_line: Option<(f64, &str)>,
) where
    I: ExactSizeIterator<Item = f64> + Clone,
{
    let n = data.len();
    card(ui, |ui| {
        ui.horizontal(|ui| {
            ui.label(heavy(title, 15.0).color(CYAN));
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if n >= 2 {
                    let mut min_v = f64::INFINITY;
                    let mut max_v = f64::NEG_INFINITY;
                    let mut sum_v = 0.0;
                    for v in data.clone() {
                        if v < min_v {
                            min_v = v;
                        }
                        if v > max_v {
                            max_v = v;
                        }
                        sum_v += v;
                    }
                    let avg_v = sum_v / n as f64;
                    ui.label(
                        RichText::new(format!(
                            "min {min_v:.2}{unit}   avg {avg_v:.2}{unit}   max {max_v:.2}{unit}"
                        ))
                        .monospace()
                        .size(11.5)
                        .color(SOFT),
                    );
                } else {
                    ui.label(RichText::new("waiting for samples").size(11.5).color(DIM));
                }
            });
        });
        ui.add_space(6.0);

        let desired = Vec2::new(ui.available_width().max(260.0), 112.0);
        let (rect, _) = ui.allocate_exact_size(desired, Sense::hover());
        let painter = ui.painter_at(rect);
        painter.rect_filled(rect, CornerRadius::same(0), CONSOLE);
        painter.rect_stroke(
            rect,
            CornerRadius::same(0),
            Stroke::new(1.5_f32, with_alpha(CAPTION, 70)),
            StrokeKind::Inside,
        );

        let pad = 10.0;
        let inner = Rect::from_min_max(
            Pos2::new(rect.left() + pad, rect.top() + pad),
            Pos2::new(rect.right() - pad, rect.bottom() - pad),
        );

        for step in 1..4 {
            let y = inner.top() + inner.height() * (step as f32 / 4.0);
            painter.line_segment(
                [Pos2::new(inner.left(), y), Pos2::new(inner.right(), y)],
                Stroke::new(1.0_f32, with_alpha(CAPTION, 28)),
            );
        }

        if n < 2 {
            return;
        }

        let mut min_v = f64::INFINITY;
        let mut max_v = f64::NEG_INFINITY;
        for v in data.clone() {
            if v < min_v {
                min_v = v;
            }
            if v > max_v {
                max_v = v;
            }
        }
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
                Stroke::new(1.0_f32, with_alpha(YELLOW, 150)),
            );
            painter.text(
                Pos2::new(inner.left() + 4.0, (y - 13.0).max(inner.top())),
                egui::Align2::LEFT_TOP,
                ref_label,
                heavy_font(10.0),
                with_alpha(YELLOW, 220),
            );
        }

        let step_x = inner.width() / (n - 1) as f32;
        let fill_color = with_alpha(color, 40);
        let mut mesh = egui::Mesh::default();
        mesh.vertices.reserve(n * 2);
        mesh.indices.reserve((n - 1) * 6);
        let mut line_pts = Vec::with_capacity(n);
        let white_uv = egui::epaint::WHITE_UV;
        for (i, val) in data.enumerate() {
            let x = inner.left() + i as f32 * step_x;
            let norm = ((val - min_v) / span) as f32;
            let y = inner.bottom() - norm * inner.height();
            let top = Pos2::new(x, y);
            let bot = Pos2::new(x, inner.bottom());
            line_pts.push(top);
            mesh.vertices.push(egui::epaint::Vertex {
                pos: top,
                uv: white_uv,
                color: fill_color,
            });
            mesh.vertices.push(egui::epaint::Vertex {
                pos: bot,
                uv: white_uv,
                color: fill_color,
            });
            if i > 0 {
                let base = ((i - 1) * 2) as u32;
                mesh.indices.extend_from_slice(&[
                    base,
                    base + 2,
                    base + 3,
                    base,
                    base + 3,
                    base + 1,
                ]);
            }
        }
        painter.add(Shape::mesh(mesh));
        painter.add(Shape::line(line_pts, Stroke::new(2.5_f32, color)));
    });
}

/// Dark slanted strip with a status dot and text (bottom-left of the window).
pub fn status_strip(ui: &mut egui::Ui, dot: Color32, text: &str) {
    let shown = if text.chars().count() > 96 {
        format!("{}…", text.chars().take(95).collect::<String>())
    } else {
        text.to_string()
    };
    let galley = ui
        .painter()
        .layout_no_wrap(shown, FontId::monospace(12.0), SOFT);
    let h = 26.0;
    let w = galley.size().x + 44.0;
    let (rect, _) = ui.allocate_exact_size(Vec2::new(w, h), Sense::hover());
    let p = ui.painter();
    p.add(Shape::convex_polygon(
        slant_points(rect, 7.0),
        with_alpha(CONSOLE, 200),
        Stroke::NONE,
    ));
    p.circle_filled(Pos2::new(rect.left() + 18.0, rect.center().y), 4.0, dot);
    p.galley(
        Pos2::new(rect.left() + 30.0, rect.center().y - galley.size().y * 0.5),
        galley,
        SOFT,
    );
}

/// Skewed cyan progress bar followed by its label.
pub fn progress_strip(ui: &mut egui::Ui, frac: f32, width: f32, text: &str) {
    let h = 16.0;
    let (rect, _) = ui.allocate_exact_size(Vec2::new(width, h), Sense::hover());
    let p = ui.painter();
    let cut = 4.0;
    p.add(Shape::convex_polygon(
        slant_points(rect, cut),
        with_alpha(CONSOLE, 210),
        Stroke::NONE,
    ));
    let fill_w = (rect.width() * frac.clamp(0.0, 1.0)).max(cut * 2.0);
    let fill = Rect::from_min_size(rect.min, Vec2::new(fill_w, h));
    p.add(Shape::convex_polygon(
        slant_points(fill, cut),
        CYAN,
        Stroke::NONE,
    ));
    ui.label(heavy(text, 12.0).color(Color32::WHITE));
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tiny_png(color_type: png::ColorType, pixels: &[u8], w: u32, h: u32) -> Vec<u8> {
        let mut out = Vec::new();
        let mut enc = png::Encoder::new(&mut out, w, h);
        enc.set_color(color_type);
        enc.set_depth(png::BitDepth::Eight);
        let mut writer = enc.write_header().expect("png header");
        writer.write_image_data(pixels).expect("png data");
        drop(writer);
        out
    }

    #[test]
    fn decodes_rgb_and_rgba_pngs() {
        let rgb = decode_png(&tiny_png(
            png::ColorType::Rgb,
            &[10, 20, 30, 40, 50, 60],
            2,
            1,
        ))
        .expect("rgb png");
        assert_eq!(rgb.size, [2, 1]);
        assert_eq!(rgb.pixels[1], Color32::from_rgb(40, 50, 60));
        let rgba =
            decode_png(&tiny_png(png::ColorType::Rgba, &[1, 2, 3, 255], 1, 1)).expect("rgba png");
        assert_eq!(rgba.pixels[0], Color32::from_rgb(1, 2, 3));
        assert!(decode_png(b"not a png").is_none());
    }

    /// Glyph colour a text shape is rendered with, as epaint resolves it.
    fn glyph_color(text: &egui::epaint::TextShape) -> Color32 {
        text.override_text_color.unwrap_or_else(|| {
            let c = text.galley.job.sections[0].format.color;
            if c == Color32::PLACEHOLDER {
                text.fallback_color
            } else {
                c
            }
        })
    }

    fn collect_text(shape: &Shape, out: &mut Vec<egui::epaint::TextShape>) {
        match shape {
            Shape::Text(t) => out.push(t.clone()),
            Shape::Vec(v) => v.iter().for_each(|s| collect_text(s, out)),
            _ => {}
        }
    }

    #[test]
    fn title_shadow_is_dark_not_a_second_white_title() {
        let ctx = egui::Context::default();
        apply_theme(&ctx, CYAN);
        let out = ctx.run(egui::RawInput::default(), |ctx| {
            egui::CentralPanel::default().show(ctx, |ui| {
                page_header(ui, "Dashboard", "");
                brand(ui, "linux");
            });
        });
        let mut texts = Vec::new();
        for clipped in &out.shapes {
            collect_text(&clipped.shape, &mut texts);
        }
        for title in ["DASHBOARD", "DOPAMINE"] {
            let passes: Vec<_> = texts.iter().filter(|t| t.galley.text() == title).collect();
            assert_eq!(passes.len(), 2, "{title}: shadow + text");
            let (shadow, face) = (passes[0], passes[1]);
            assert!(
                shadow.pos.y > face.pos.y,
                "{title}: shadow sits below the text"
            );
            assert_eq!(glyph_color(face), Color32::WHITE, "{title}: text colour");
            assert_ne!(
                glyph_color(shadow),
                Color32::WHITE,
                "{title}: shadow must not be white"
            );
            assert!(
                glyph_color(shadow).r() < 0x20,
                "{title}: shadow must be dark"
            );
        }
    }

    #[test]
    fn local_assets_are_optional() {
        let dir =
            std::env::temp_dir().join(format!("dopamine_studio_assets_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let ctx = egui::Context::default();
        apply_theme(&ctx, CYAN);
        assert_eq!(load_local_assets(&ctx, &dir), LocalAssets::default());

        std::fs::create_dir_all(dir.join(UI_ASSETS_DIR)).unwrap();
        let art = tiny_png(png::ColorType::Rgb, &[20, 104, 194, 62, 240, 207], 2, 1);
        std::fs::write(dir.join(UI_ASSETS_DIR).join("background.png"), art).unwrap();
        let found = load_local_assets(&ctx, &dir);
        assert!(found.background && !found.brand_font);
        let stored: Option<egui::TextureHandle> =
            ctx.data(|d| d.get_temp(egui::Id::new(BG_TEXTURE_ID)));
        assert_eq!(stored.map(|t| t.size()), Some([2, 1]));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn decodes_grayscale_grayscale_alpha_and_indexed_pngs() {
        let gray =
            decode_png(&tiny_png(png::ColorType::Grayscale, &[100, 200], 2, 1)).expect("gray png");
        assert_eq!(gray.pixels[0], Color32::from_rgb(100, 100, 100));
        assert_eq!(gray.pixels[1], Color32::from_rgb(200, 200, 200));

        let ga = decode_png(&tiny_png(
            png::ColorType::GrayscaleAlpha,
            &[80, 255, 160, 128],
            2,
            1,
        ))
        .expect("gray-alpha png");
        assert_eq!(ga.size, [2, 1]);
        assert_eq!(
            ga.pixels[0],
            Color32::from_rgba_unmultiplied(80, 80, 80, 255)
        );

        // Indexed palette PNG is expanded to RGB by normalize_to_color8
        let mut pal_png = Vec::new();
        {
            let mut enc = png::Encoder::new(&mut pal_png, 2, 1);
            enc.set_color(png::ColorType::Indexed);
            enc.set_depth(png::BitDepth::Eight);
            enc.set_palette(vec![255, 0, 0, 0, 255, 0]);
            let mut w = enc.write_header().unwrap();
            w.write_image_data(&[0, 1]).unwrap();
        }
        let indexed = decode_png(&pal_png).expect("indexed png");
        assert_eq!(indexed.pixels[0], Color32::from_rgb(255, 0, 0));
        assert_eq!(indexed.pixels[1], Color32::from_rgb(0, 255, 0));
    }

    #[test]
    fn apply_theme_with_assets_and_split_roots_load_fonts_and_background() {
        let base = crate::test_support::unique_temp_dir("dopamine_theme_split");
        let data_root = base.join("data");
        let app_root = base.join("app");
        std::fs::create_dir_all(data_root.join(UI_ASSETS_DIR)).unwrap();
        std::fs::create_dir_all(app_root.join(BRAND_FONT_DIR)).unwrap();

        let art = tiny_png(png::ColorType::Rgb, &[1, 2, 3, 4, 5, 6], 2, 1);
        std::fs::write(data_root.join(UI_ASSETS_DIR).join("background.png"), art).unwrap();
        let bundled = include_bytes!("../assets/fonts/Nunito-Bold.ttf");
        std::fs::write(
            app_root.join(BRAND_FONT_DIR).join("BespokeSans-Bold.otf"),
            bundled,
        )
        .unwrap();
        std::fs::write(
            app_root
                .join(BRAND_FONT_DIR)
                .join("BespokeSans-Extrabold.otf"),
            bundled,
        )
        .unwrap();

        let ctx = egui::Context::default();
        let found = apply_theme_with_assets(&ctx, CYAN, &data_root, &app_root);
        assert_eq!(
            found,
            LocalAssets {
                brand_font: true,
                background: true,
            }
        );

        let same_found = load_local_assets_from(&ctx, &app_root, &app_root);
        assert!(same_found.brand_font && !same_found.background);

        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn geometry_color_helpers_and_paint_background_branches() {
        assert_eq!(text_on(Color32::WHITE), INK);
        assert_eq!(text_on(CONSOLE), Color32::WHITE);
        assert_eq!(with_alpha(CYAN, 42).a(), 42);
        assert_eq!(
            lerp_color(Color32::BLACK, Color32::WHITE, -1.0),
            Color32::BLACK
        );
        assert_eq!(
            lerp_color(Color32::BLACK, Color32::WHITE, 2.0),
            Color32::WHITE
        );

        let r = Rect::from_min_size(Pos2::new(10.0, 20.0), Vec2::new(100.0, 40.0));
        assert_eq!(slant_points(r, 6.0).len(), 4);
        assert_eq!(cut_points(r, 8.0).len(), 6);
        assert!(matches!(plate(YELLOW, r, 6.0, 0.0), Shape::Vec(v) if v.len() == 1));
        assert!(matches!(plate(YELLOW, r, 6.0, 4.0), Shape::Vec(v) if v.len() == 2));
        assert!(matches!(panel_shape(r, 8.0, 0.0), Shape::Vec(v) if v.len() == 2));
        assert!(matches!(panel_shape(r, 8.0, 4.0), Shape::Vec(v) if v.len() == 3));

        // 1. Gradient background (no art loaded)
        let ctx = egui::Context::default();
        apply_theme(&ctx, CYAN);
        let out_grad = ctx.run(
            egui::RawInput {
                screen_rect: Some(Rect::from_min_size(Pos2::ZERO, Vec2::new(800.0, 600.0))),
                ..Default::default()
            },
            paint_background,
        );
        assert!(!out_grad.shapes.is_empty());

        // 2. Art texture loaded: test both screen_aspect > image_aspect and screen_aspect <= image_aspect
        let tex_img = decode_png(&tiny_png(
            png::ColorType::Rgb,
            &[10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120],
            2,
            2,
        ))
        .unwrap();
        let tex = ctx.load_texture(BG_TEXTURE_ID, tex_img, egui::TextureOptions::LINEAR);
        ctx.data_mut(|d| d.insert_temp(egui::Id::new(BG_TEXTURE_ID), tex));

        for size in [Vec2::new(1200.0, 400.0), Vec2::new(400.0, 1000.0)] {
            let out_art = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, size)),
                    ..Default::default()
                },
                paint_background,
            );
            assert!(!out_art.shapes.is_empty());
        }
    }

    #[test]
    fn renders_all_widgets_and_handles_toggle_and_hover_interactions() {
        use crate::test_support::{click_at, find_text_center};

        let ctx = egui::Context::default();
        apply_theme(&ctx, CYAN);
        let mut toggle_val = false;
        let mut text_buf = "hello".to_string();
        let size = Vec2::new(900.0, 900.0);

        let mut render = |ctx: &egui::Context| {
            egui::CentralPanel::default().show(ctx, |ui| {
                page_header(ui, "Arena", "Subtitle text");
                section_header(ui, "Section", "Desc", Some(("BADGE", CYAN)));
                section_header(ui, "Bare", "", None);
                console_frame(ui, |ui| {
                    ui.label("console");
                });
                accent_card(ui, CYAN, |ui| {
                    ui.horizontal(|ui| {
                        pill(ui, "LIGHT", YELLOW);
                        pill(ui, "DARK", TEAM_RED);
                        status_dot_pill(ui, "READY", STATUS_OK);
                        dark_badge(ui, "LINUX");
                    });
                    ui.horizontal(|ui| {
                        let _ = primary_button(
                            ui,
                            "Play DopamineBH",
                            CYAN,
                            Vec2::new(140.0, 36.0),
                            true,
                        );
                        let _ = primary_button(ui, "Disabled", CYAN, Vec2::new(100.0, 36.0), false);
                        let _ = secondary_button(ui, "Secondary", Vec2::new(100.0, 32.0), true);
                        let _ = danger_button(ui, "Danger", Vec2::new(100.0, 32.0), true);
                        let _ = choice_button(ui, "60", true);
                        let _ = choice_button(ui, "120", false);
                    });
                    let _ = nav_button(ui, "Dashboard", true, CYAN);
                    let _ = nav_button(ui, "Settings", false, CYAN);
                    setting_row(ui, "VSync", "Locks frame pacing", |ui| {
                        let _ = toggle(ui, &mut toggle_val);
                    });
                    setting_row(ui, "NoDesc", "", |ui| {
                        ui.add(dark_input(egui::TextEdit::singleline(&mut text_buf)));
                    });
                    key_hints(ui, &[("F10", "Overlay"), ("Esc", "Back")]);
                    meta_chips(ui, &["v1.0".to_string(), "x86_64".to_string()]);
                    kpi_tile(ui, "FPS", "240.0", "avg 4.16 ms", STATUS_OK);
                    sidebar_rail(ui, 10.0);
                    status_strip(ui, STATUS_OK, "Short status");
                    status_strip(ui, STATUS_ERR, &"x".repeat(120));
                    progress_strip(ui, 0.5, 160.0, "Halfway");
                });
                draw_area_chart(ui, "Empty", " ms", std::iter::empty(), CYAN, None);
                draw_area_chart(
                    ui,
                    "Constant",
                    " ms",
                    [8.0, 8.0, 8.0].into_iter(),
                    CYAN,
                    Some((8.33, "120 Hz")),
                );
                draw_area_chart(
                    ui,
                    "Trend",
                    " fps",
                    [110.0, 120.0, 118.0, 125.0].into_iter(),
                    STATUS_OK,
                    None,
                );
            });
        };

        let out1 = ctx.run(
            egui::RawInput {
                screen_rect: Some(Rect::from_min_size(Pos2::ZERO, size)),
                ..Default::default()
            },
            &mut render,
        );
        assert!(!out1.shapes.is_empty());

        // Hover and press on the Play button to exercise hover lift & pointer-down color lerp
        if let Some(play_pos) = find_text_center(&out1.shapes, "PLAY DOPAMINEBH") {
            let _ = click_at(&ctx, size, play_pos, &mut render);
        }

        // Render a standalone toggle at known coordinates and click it to verify state flip
        let mut flipped_state = false;
        let toggle_rect = std::cell::Cell::new(Rect::NOTHING);
        let mut render_toggle = |ctx: &egui::Context| {
            egui::CentralPanel::default().show(ctx, |ui| {
                toggle_rect.set(toggle(ui, &mut flipped_state).rect);
            });
        };
        let _ = ctx.run(
            egui::RawInput {
                screen_rect: Some(Rect::from_min_size(Pos2::ZERO, Vec2::new(200.0, 100.0))),
                ..Default::default()
            },
            &mut render_toggle,
        );
        let pos = toggle_rect.get().center();
        let _ = click_at(&ctx, Vec2::new(200.0, 100.0), pos, &mut render_toggle);
        assert!(flipped_state, "clicking toggle should flip state to true");
    }
}
