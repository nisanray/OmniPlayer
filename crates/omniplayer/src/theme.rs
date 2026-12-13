//! Apply a JSON skin to egui visuals/style.

use eframe::egui::{self, Color32, CornerRadius, Stroke};
use omniplayer_core::skin::{parse_hex_color, Skin};

pub fn color(hex: &str, fallback: Color32) -> Color32 {
    match parse_hex_color(hex) {
        Some((r, g, b)) => Color32::from_rgb(r, g, b),
        None => fallback,
    }
}

fn with_alpha(c: Color32, alpha: f32) -> Color32 {
    let a = (alpha.clamp(0.0, 1.0) * 255.0) as u8;
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), a)
}

pub fn apply_skin(
    ctx: &egui::Context,
    skin: &Skin,
    accent_override: &str,
    opacity: f32,
    font_size: f32,
) {
    let colors = &skin.colors;
    let accent_hex = if accent_override.is_empty() {
        colors.accent.as_str()
    } else {
        accent_override
    };
    let accent = color(accent_hex, Color32::from_rgb(0x3d, 0x8b, 0xfd));
    let background = color(&colors.background, Color32::from_rgb(20, 23, 28));
    let surface = color(&colors.surface, Color32::from_rgb(29, 33, 41));
    let surface_alt = color(&colors.surface_alt, Color32::from_rgb(38, 44, 56));
    let text = color(&colors.text, Color32::from_rgb(232, 236, 243));
    let text_muted = color(&colors.text_muted, Color32::from_rgb(154, 165, 181));
    let border = color(&colors.border, Color32::from_rgb(49, 58, 74));
    let selection = color(&colors.selection, Color32::from_rgb(44, 74, 115));

    let mut visuals = if skin.is_light() {
        egui::Visuals::light()
    } else {
        egui::Visuals::dark()
    };
    visuals.panel_fill = with_alpha(background, opacity);
    visuals.window_fill = with_alpha(surface, opacity.max(0.85));
    visuals.extreme_bg_color = surface_alt;
    visuals.faint_bg_color = surface;
    visuals.code_bg_color = surface_alt;
    visuals.override_text_color = Some(text);
    visuals.hyperlink_color = accent;
    visuals.selection.bg_fill = selection;
    visuals.selection.stroke = Stroke::new(1.0_f32, accent);
    visuals.window_stroke = Stroke::new(1.0_f32, border);
    visuals.window_corner_radius = CornerRadius::same(skin.radius.round() as u8);
    visuals.menu_corner_radius = CornerRadius::same(skin.radius.round() as u8);
    visuals.slider_trailing_fill = true;

    let radius = CornerRadius::same((skin.radius * 0.7).round() as u8);
    for widget in [
        &mut visuals.widgets.noninteractive,
        &mut visuals.widgets.inactive,
        &mut visuals.widgets.hovered,
        &mut visuals.widgets.active,
        &mut visuals.widgets.open,
    ] {
        widget.corner_radius = radius;
        widget.fg_stroke = Stroke::new(1.0_f32, text);
        widget.bg_stroke = Stroke::new(1.0_f32, border);
    }
    visuals.widgets.noninteractive.bg_fill = surface;
    visuals.widgets.noninteractive.weak_bg_fill = surface;
    visuals.widgets.inactive.bg_fill = surface_alt;
    visuals.widgets.inactive.weak_bg_fill = surface_alt;
    visuals.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, text_muted);
    visuals.widgets.hovered.bg_fill = selection;
    visuals.widgets.hovered.weak_bg_fill = selection;
    visuals.widgets.active.bg_fill = accent;
    visuals.widgets.active.weak_bg_fill = accent;
    visuals.widgets.open.bg_fill = surface_alt;
    visuals.widgets.open.weak_bg_fill = surface_alt;

    ctx.set_visuals(visuals);

    let mut style = (*ctx.style()).clone();
    style.spacing.item_spacing = egui::vec2(6.0, 6.0);
    style.spacing.button_padding = egui::vec2(8.0, 4.0);
    style.spacing.slider_width = 160.0;
    let scale = font_size / 14.0;
    for (_, font_id) in style.text_styles.iter_mut() {
        font_id.size = (font_id.size * scale).clamp(9.0, 32.0);
    }
    ctx.set_style(style);
}
