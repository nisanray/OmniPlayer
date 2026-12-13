//! OmniPlayer - open-source, highly customizable, cross-platform media
//! player. Pure Rust: egui (glow/OpenGL) UI + libmpv playback/rendering.
//! Original code; a feature/workflow alternative to PotPlayer, not a copy.

mod app;
mod dialogs;
mod engine;
mod theme;
mod ui;

use app::{OmniApp, SmokeOptions};
use eframe::egui;
use omniplayer_core::config::Config;
use std::path::PathBuf;

const HELP: &str = "\
OmniPlayer - open-source, highly customizable media player (Rust + egui + libmpv)

USAGE:
    omniplayer [OPTIONS] [FILE|URL ...]

OPTIONS:
    -h, --help       Show this help
    -V, --version    Show version

Files, folders, playlists (.m3u/.m3u8), subtitles and URLs passed on the
command line are opened at startup. Everything else (skins, hotkeys,
equalizer, bookmarks, ...) is customizable inside the app: Preferences is
Ctrl+, and the hotkey editor lives under Tools.

Config:  <OS config dir>/omniplayer/config.json
Skins:   <OS config dir>/omniplayer/skins/*.json (plus 3 bundled)
";

fn config_path() -> PathBuf {
    if let Some(dirs) = directories::ProjectDirs::from("dev", "nisanray", "OmniPlayer") {
        return dirs.config_dir().join("config.json");
    }
    PathBuf::from("omniplayer-config.json")
}

fn main() -> eframe::Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut files: Vec<String> = Vec::new();
    for arg in &args {
        match arg.as_str() {
            "-h" | "--help" => {
                print!("{HELP}");
                return Ok(());
            }
            "-V" | "--version" => {
                println!("omniplayer {}", env!("CARGO_PKG_VERSION"));
                return Ok(());
            }
            _ => files.push(arg.clone()),
        }
    }

    let config_path = config_path();
    let config = std::fs::read_to_string(&config_path)
        .map(|text| Config::from_json(&text).sanitized())
        .unwrap_or_default();

    // Headless verification hook: OMNIPLAYER_SMOKE_SECS=5
    // OMNIPLAYER_SMOKE_SHOT=/tmp/shot.ppm omniplayer test.mp4
    let smoke = std::env::var("OMNIPLAYER_SMOKE_SECS")
        .ok()
        .map(|secs| SmokeOptions {
            after_secs: secs.parse().unwrap_or(5.0),
            shot_path: std::env::var("OMNIPLAYER_SMOKE_SHOT")
                .ok()
                .map(PathBuf::from),
        });

    let mut viewport = egui::ViewportBuilder::default()
        .with_title("OmniPlayer")
        .with_inner_size([config.window_size[0], config.window_size[1]])
        .with_min_inner_size([480.0, 320.0]);
    if let Some(pos) = config.window_pos {
        viewport = viewport.with_position([pos[0], pos[1]]);
    }
    if config.always_on_top {
        viewport = viewport.with_window_level(egui::WindowLevel::AlwaysOnTop);
    }

    let options = eframe::NativeOptions {
        viewport,
        // Glow/OpenGL is required: mpv's render API paints into this context.
        renderer: eframe::Renderer::Glow,
        ..Default::default()
    };

    eframe::run_native(
        "OmniPlayer",
        options,
        Box::new(move |cc| {
            Ok(Box::new(OmniApp::new(
                cc,
                config,
                config_path,
                files,
                smoke,
            )))
        }),
    )
}
