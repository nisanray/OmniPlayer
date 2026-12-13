//! Persisted user configuration (JSON in the OS config dir).
//! Every field has a serde default so old/new config files always load.

use crate::bookmarks::Bookmark;
use crate::playlist::RepeatMode;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct VideoAdjust {
    pub brightness: i64,
    pub contrast: i64,
    pub saturation: i64,
    pub hue: i64,
    pub gamma: i64,
    pub sharpness: f64,
}

impl Default for VideoAdjust {
    fn default() -> Self {
        Self {
            brightness: 0,
            contrast: 0,
            saturation: 0,
            hue: 0,
            gamma: 0,
            sharpness: 0.0,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct Config {
    // Appearance
    pub skin_id: String,
    /// Hex color overriding the skin accent; empty = use skin accent.
    pub accent_override: String,
    /// Whole-window opacity 0.3..=1.0 (applied where the OS allows).
    pub opacity: f32,
    pub font_size: f32,
    pub show_status_bar: bool,
    pub show_toolbar: bool,

    // Playback
    pub volume: f64,
    pub muted: bool,
    pub speed: f64,
    pub seek_step: f64,
    pub seek_step_big: f64,
    pub hwdec: bool,
    pub deinterlace: bool,
    pub resume_playback: bool,
    pub repeat_mode: RepeatMode,
    pub shuffle: bool,

    // Video / audio / subtitles
    pub video_adjust: VideoAdjust,
    /// "auto", "16:9", "4:3", "21:9", "1:1", "stretch"
    pub aspect: String,
    pub eq_bands: [f64; 10],
    pub eq_preset: String,
    pub loudnorm: bool,
    pub audio_delay: f64,
    pub sub_delay: f64,
    pub sub_font_size: i64,
    pub sub_color: String,
    pub sub_pos: i64,
    pub screenshot_dir: String,

    // Window
    pub window_size: [f32; 2],
    pub window_pos: Option<[f32; 2]>,
    pub always_on_top: bool,
    pub playlist_visible: bool,
    pub playlist_width: f32,

    // Library state
    pub recent_files: Vec<String>,
    pub resume_positions: HashMap<String, f64>,
    pub bookmarks: HashMap<String, Vec<Bookmark>>,
    pub hotkeys: HashMap<String, String>,
}

impl Default for Config {
    fn default() -> Self {
        Self {
            skin_id: "midnight".to_string(),
            accent_override: String::new(),
            opacity: 1.0,
            font_size: 14.0,
            show_status_bar: true,
            show_toolbar: true,
            volume: 80.0,
            muted: false,
            speed: 1.0,
            seek_step: 5.0,
            seek_step_big: 30.0,
            // Off by default: hardware decoding can produce black frames
            // with embedded rendering on some drivers; enable in Preferences.
            hwdec: false,
            deinterlace: false,
            resume_playback: true,
            repeat_mode: RepeatMode::Off,
            shuffle: false,
            video_adjust: VideoAdjust::default(),
            aspect: "auto".to_string(),
            eq_bands: [0.0; 10],
            eq_preset: "Flat".to_string(),
            loudnorm: false,
            audio_delay: 0.0,
            sub_delay: 0.0,
            sub_font_size: 55,
            sub_color: "#FFFFFF".to_string(),
            sub_pos: 100,
            screenshot_dir: String::new(),
            window_size: [1100.0, 680.0],
            window_pos: None,
            always_on_top: false,
            playlist_visible: true,
            playlist_width: 280.0,
            recent_files: Vec::new(),
            resume_positions: HashMap::new(),
            bookmarks: HashMap::new(),
            hotkeys: HashMap::new(),
        }
    }
}

impl Config {
    pub fn from_json(text: &str) -> Config {
        serde_json::from_str(text).unwrap_or_default()
    }

    pub fn to_json(&self) -> String {
        serde_json::to_string_pretty(self).unwrap_or_else(|_| "{}".to_string())
    }

    /// Clamp values coming from disk / UI into sane ranges.
    pub fn sanitized(mut self) -> Self {
        self.opacity = self.opacity.clamp(0.3, 1.0);
        self.font_size = self.font_size.clamp(10.0, 24.0);
        self.volume = self.volume.clamp(0.0, 150.0);
        self.speed = self.speed.clamp(0.25, 3.0);
        self.seek_step = self.seek_step.clamp(1.0, 120.0);
        self.seek_step_big = self.seek_step_big.clamp(5.0, 600.0);
        self.window_size[0] = self.window_size[0].clamp(480.0, 7680.0);
        self.window_size[1] = self.window_size[1].clamp(320.0, 4320.0);
        self.playlist_width = self.playlist_width.clamp(160.0, 600.0);
        self.eq_bands = crate::equalizer::sanitize_bands(&self.eq_bands);
        self.recent_files.truncate(30);
        self
    }

    pub fn push_recent(&mut self, path: &str) {
        self.recent_files.retain(|p| p != path);
        self.recent_files.insert(0, path.to_string());
        self.recent_files.truncate(30);
    }

    pub fn set_resume(&mut self, path: &str, pos: f64, duration: f64) {
        // Don't resume at the very start or within the last 10 seconds.
        if pos > 10.0 && (duration <= 0.0 || pos < duration - 10.0) {
            self.resume_positions.insert(path.to_string(), pos);
        } else {
            self.resume_positions.remove(path);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip_and_defaults() {
        let mut cfg = Config::default();
        cfg.skin_id = "neon".into();
        cfg.volume = 42.0;
        let loaded = Config::from_json(&cfg.to_json());
        assert_eq!(loaded.skin_id, "neon");
        assert_eq!(loaded.volume, 42.0);

        // Partial / broken JSON still loads with defaults.
        let partial = Config::from_json(r#"{"volume": 10}"#);
        assert_eq!(partial.volume, 10.0);
        assert_eq!(partial.skin_id, "midnight");
        assert_eq!(Config::from_json("not json").volume, 80.0);
    }

    #[test]
    fn sanitize_and_recent() {
        let mut cfg = Config::default();
        cfg.opacity = 5.0;
        cfg.speed = 99.0;
        let cfg = cfg.sanitized();
        assert_eq!(cfg.opacity, 1.0);
        assert_eq!(cfg.speed, 3.0);

        let mut cfg = Config::default();
        cfg.push_recent("a.mp4");
        cfg.push_recent("b.mp4");
        cfg.push_recent("a.mp4");
        assert_eq!(cfg.recent_files, vec!["a.mp4", "b.mp4"]);

        cfg.set_resume("a.mp4", 100.0, 600.0);
        assert_eq!(cfg.resume_positions["a.mp4"], 100.0);
        cfg.set_resume("a.mp4", 595.0, 600.0);
        assert!(!cfg.resume_positions.contains_key("a.mp4"));
    }
}
