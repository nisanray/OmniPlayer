//! JSON skin engine. A skin is a plain JSON file (see `skins/*.json` in the
//! repo root); users copy one, change colors, and drop it into the config
//! dir's `skins/` folder.

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SkinColors {
    pub accent: String,
    #[serde(default = "default_accent_text")]
    pub accent_text: String,
    pub background: String,
    pub border: String,
    pub selection: String,
    #[serde(default)]
    pub slider_track: String,
    pub surface: String,
    pub surface_alt: String,
    pub text: String,
    pub text_muted: String,
    #[serde(default = "default_video_bg")]
    pub video_background: String,
}

fn default_accent_text() -> String {
    "#ffffff".to_string()
}
fn default_video_bg() -> String {
    "#000000".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Skin {
    pub id: String,
    pub name: String,
    #[serde(default)]
    pub author: String,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub font_family: String,
    #[serde(default = "default_radius")]
    pub radius: f32,
    pub colors: SkinColors,
}

fn default_radius() -> f32 {
    8.0
}

impl Skin {
    pub fn from_json(text: &str) -> Result<Skin, String> {
        serde_json::from_str(text).map_err(|e| e.to_string())
    }

    /// True for light skins (bright background) - used to pick egui's base
    /// light/dark visuals before applying skin colors.
    pub fn is_light(&self) -> bool {
        match parse_hex_color(&self.colors.background) {
            Some((r, g, b)) => {
                // Rec. 601 luma
                (0.299 * r as f32 + 0.587 * g as f32 + 0.114 * b as f32) > 140.0
            }
            None => false,
        }
    }
}

/// `"#3d8bfd"` / `"3d8bfd"` / `"#fff"` -> `(r, g, b)`.
pub fn parse_hex_color(text: &str) -> Option<(u8, u8, u8)> {
    let hex = text.trim().trim_start_matches('#');
    match hex.len() {
        6 => Some((
            u8::from_str_radix(&hex[0..2], 16).ok()?,
            u8::from_str_radix(&hex[2..4], 16).ok()?,
            u8::from_str_radix(&hex[4..6], 16).ok()?,
        )),
        3 => {
            let expand = |i: usize| {
                let v = u8::from_str_radix(&hex[i..i + 1], 16).ok()?;
                Some(v * 17)
            };
            Some((expand(0)?, expand(1)?, expand(2)?))
        }
        _ => None,
    }
}

pub fn to_hex_color((r, g, b): (u8, u8, u8)) -> String {
    format!("#{r:02x}{g:02x}{b:02x}")
}

/// The three bundled skins, embedded from the repo-root `skins/` folder so
/// the single binary works without external files.
pub fn bundled_skins() -> Vec<Skin> {
    [
        include_str!("../../../skins/midnight.json"),
        include_str!("../../../skins/daylight.json"),
        include_str!("../../../skins/neon.json"),
    ]
    .iter()
    .filter_map(|text| Skin::from_json(text).ok())
    .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_colors() {
        assert_eq!(parse_hex_color("#3d8bfd"), Some((0x3d, 0x8b, 0xfd)));
        assert_eq!(parse_hex_color("fff"), Some((255, 255, 255)));
        assert_eq!(parse_hex_color("nope"), None);
        assert_eq!(to_hex_color((0x3d, 0x8b, 0xfd)), "#3d8bfd");
    }

    #[test]
    fn bundled_skins_parse() {
        let skins = bundled_skins();
        assert_eq!(skins.len(), 3);
        let ids: Vec<&str> = skins.iter().map(|s| s.id.as_str()).collect();
        assert_eq!(ids, vec!["midnight", "daylight", "neon"]);
        assert!(!skins[0].is_light());
        assert!(skins[1].is_light());
        assert!(!skins[2].is_light());
    }
}
