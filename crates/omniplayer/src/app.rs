//! OmniApp: state, playback logic and the egui layout.

use crate::engine::{parse_chapters, parse_tracks, Chapter, Engine, SharedEngine, Track};
use libmpv2::events::Event;
use omniplayer_core::config::Config;
use omniplayer_core::hotkeys;
use omniplayer_core::media;
use omniplayer_core::playlist::Playlist;
use omniplayer_core::skin::Skin;
use omniplayer_core::timefmt::format_time;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

pub struct SmokeOptions {
    pub after_secs: f64,
    pub shot_path: Option<PathBuf>,
}

pub struct OmniApp {
    pub config: Config,
    pub config_path: PathBuf,
    pub config_dir: PathBuf,
    pub engine: SharedEngine,
    pub playlist: Playlist,
    pub skins: Vec<Skin>,
    pub hotkeys: HashMap<String, String>,

    pub current_path: Option<String>,
    pub title: String,
    pub position: f64,
    pub duration: f64,
    pub paused: bool,
    pub tracks: Vec<Track>,
    pub chapters: Vec<Chapter>,
    pub current_chapter: i64,
    pub ab_a: Option<f64>,
    pub ab_b: Option<f64>,

    pub fullscreen: bool,
    pub mini: bool,
    pub(crate) prev_size: [f32; 2],
    pub status: String,
    pub(crate) status_until: Instant,
    pub(crate) pending_open: Vec<String>,
    pub(crate) theme_dirty: bool,
    last_periodic_save: Instant,
    last_track_refresh: Instant,
    pub(crate) started: Instant,
    pub(crate) smoke: Option<SmokeOptions>,
    pub(crate) smoke_shot_requested: bool,

    // Dialog state
    pub show_preferences: bool,
    pub prefs_tab: usize,
    pub show_hotkeys: bool,
    pub show_eq: bool,
    pub show_video_adjust: bool,
    pub show_bookmarks: bool,
    pub show_url: bool,
    pub url_text: String,
    pub show_goto: bool,
    pub goto_text: String,
    pub capture_hotkey: Option<String>,
    pub playlist_selected: Option<usize>,
}

impl OmniApp {
    pub fn new(
        cc: &eframe::CreationContext<'_>,
        config: Config,
        config_path: PathBuf,
        initial_files: Vec<String>,
        smoke: Option<SmokeOptions>,
    ) -> Self {
        let config_dir = config_path
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| PathBuf::from("."));
        let mut skins = omniplayer_core::skin::bundled_skins();
        // User skins from <config_dir>/skins/*.json override bundled ids.
        let user_skins = config_dir.join("skins");
        if let Ok(entries) = std::fs::read_dir(&user_skins) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.extension().map(|e| e == "json").unwrap_or(false) {
                    if let Ok(text) = std::fs::read_to_string(&path) {
                        if let Ok(skin) = Skin::from_json(&text) {
                            skins.retain(|s| s.id != skin.id);
                            skins.push(skin);
                        }
                    }
                }
            }
        }

        let engine = Engine::new(config.hwdec).expect("libmpv must initialize");
        let engine: SharedEngine = Arc::new(Mutex::new(engine));
        {
            let mut e = engine.lock().unwrap();
            e.set_repaint_ctx(cc.egui_ctx.clone());
            e.set_f64("volume", config.volume);
            e.set_bool("mute", config.muted);
            e.set_f64("speed", config.speed);
            e.init_render();
        }

        let mut playlist = Playlist::new();
        playlist.repeat = config.repeat_mode;
        playlist.shuffle = config.shuffle;

        let hotkeys = hotkeys::merge_hotkeys(&config.hotkeys);
        let mut app = Self {
            config,
            config_path,
            config_dir,
            engine,
            playlist,
            skins,
            hotkeys,
            current_path: None,
            title: String::new(),
            position: 0.0,
            duration: 0.0,
            paused: true,
            tracks: Vec::new(),
            chapters: Vec::new(),
            current_chapter: -1,
            ab_a: None,
            ab_b: None,
            fullscreen: false,
            mini: false,
            prev_size: [1100.0, 680.0],
            status: String::new(),
            status_until: Instant::now(),
            pending_open: initial_files,
            theme_dirty: true,
            last_periodic_save: Instant::now(),
            last_track_refresh: Instant::now() - Duration::from_secs(10),
            started: Instant::now(),
            smoke,
            smoke_shot_requested: false,
            show_preferences: false,
            prefs_tab: 0,
            show_hotkeys: false,
            show_eq: false,
            show_video_adjust: false,
            show_bookmarks: false,
            show_url: false,
            url_text: String::new(),
            show_goto: false,
            goto_text: String::new(),
            capture_hotkey: None,
            playlist_selected: None,
        };
        app.apply_av_settings();
        // Debug hook for headless dialog verification.
        match std::env::var("OMNIPLAYER_SMOKE_DIALOG").as_deref() {
            Ok("preferences") => app.show_preferences = true,
            Ok("hotkeys") => app.show_hotkeys = true,
            Ok("eq") => app.show_eq = true,
            Ok("video") => app.show_video_adjust = true,
            Ok("bookmarks") => app.show_bookmarks = true,
            _ => {}
        }
        app
    }

    pub fn current_skin(&self) -> Skin {
        self.skins
            .iter()
            .find(|s| s.id == self.config.skin_id)
            .cloned()
            .unwrap_or_else(|| self.skins[0].clone())
    }

    pub fn save_config(&mut self) {
        self.config.repeat_mode = self.playlist.repeat;
        self.config.shuffle = self.playlist.shuffle;
        if let Some(parent) = self.config_path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let _ = std::fs::write(&self.config_path, self.config.to_json());
    }

    pub fn set_status(&mut self, msg: impl Into<String>) {
        self.status = msg.into();
        self.status_until = Instant::now() + Duration::from_secs(4);
    }

    /// Push EQ / video adjust / aspect / subtitle settings into mpv.
    pub fn apply_av_settings(&self) {
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        let af =
            omniplayer_core::equalizer::mpv_af_string(&self.config.eq_bands, self.config.loudnorm);
        e.set_str("af", &af);
        let va = &self.config.video_adjust;
        e.set_i64("brightness", va.brightness);
        e.set_i64("contrast", va.contrast);
        e.set_i64("saturation", va.saturation);
        e.set_i64("hue", va.hue);
        e.set_i64("gamma", va.gamma);
        e.set_str(
            "vf",
            &if va.sharpness.abs() > 0.01 {
                format!("unsharp=5:5:{:.2}", va.sharpness)
            } else {
                String::new()
            },
        );
        match self.config.aspect.as_str() {
            "stretch" => {
                e.set_str("video-aspect-override", "-1");
                e.set_bool("keepaspect", false);
            }
            "auto" => {
                e.set_str("video-aspect-override", "-1");
                e.set_bool("keepaspect", true);
            }
            ratio => {
                e.set_str("video-aspect-override", ratio);
                e.set_bool("keepaspect", true);
            }
        }
        e.set_bool("deinterlace", self.config.deinterlace);
        e.set_f64("sub-delay", self.config.sub_delay);
        e.set_f64("audio-delay", self.config.audio_delay);
        e.set_i64("sub-font-size", self.config.sub_font_size);
        e.set_str("sub-color", &self.config.sub_color);
        e.set_i64("sub-pos", self.config.sub_pos);
    }

    // ------------------------------------------------------------------
    // Opening / playback
    // ------------------------------------------------------------------

    /// Open a batch of paths/URLs: media goes to the playlist (first one
    /// plays), playlists are loaded, subtitles attach to the current file.
    pub fn open_paths(&mut self, paths: Vec<String>) {
        let mut first_new: Option<usize> = None;
        for path in paths {
            if media::is_playlist_file(&path) {
                self.load_playlist_file(&path);
                if first_new.is_none() && !self.playlist.items.is_empty() {
                    first_new = Some(0);
                }
            } else if media::is_subtitle_file(&path) {
                self.load_subtitle(&path);
            } else if media::is_media_file(&path) {
                let idx = self.playlist.add(path);
                if first_new.is_none() {
                    first_new = Some(idx);
                }
            } else if Path::new(&path).is_dir() {
                let files = scan_folder(Path::new(&path));
                for f in files {
                    let idx = self.playlist.add(f);
                    if first_new.is_none() {
                        first_new = Some(idx);
                    }
                }
            }
        }
        if let Some(idx) = first_new {
            self.play_index(idx);
        }
    }

    pub fn load_playlist_file(&mut self, path: &str) {
        let Ok(text) = std::fs::read_to_string(path) else {
            self.set_status(format!("Cannot read playlist: {path}"));
            return;
        };
        let base = Path::new(path)
            .parent()
            .map(|p| p.to_string_lossy().into_owned());
        let items = Playlist::from_m3u(&text, base.as_deref());
        let count = items.len();
        self.playlist.items = items;
        self.playlist.current = None;
        self.set_status(format!("Loaded playlist: {count} items"));
    }

    pub fn play_index(&mut self, index: usize) {
        let Some(item) = self.playlist.items.get(index).cloned() else {
            return;
        };
        self.playlist.current = Some(index);
        self.playlist_selected = Some(index);
        self.play_path(item.path);
    }

    pub fn play_path(&mut self, path: String) {
        // Remember where we left the previous file.
        if let Some(prev) = self.current_path.clone() {
            if prev != path {
                self.config.set_resume(&prev, self.position, self.duration);
            }
        }
        self.ab_a = None;
        self.ab_b = None;
        {
            let engine = self.engine.clone();
            let e = engine.lock().unwrap();
            e.set_str("ab-loop-a", "no");
            e.set_str("ab-loop-b", "no");
            let resume = if self.config.resume_playback {
                self.config
                    .resume_positions
                    .get(&path)
                    .copied()
                    .unwrap_or(0.0)
            } else {
                0.0
            };
            e.set_str("start", &format!("{resume:.3}"));
            e.command("loadfile", &[&path, "replace"]);
            e.set_bool("pause", false);
        }
        self.title = media::title_for_path(&path);
        self.current_path = Some(path.clone());
        self.config.push_recent(&path);
        self.paused = false;
        self.position = 0.0;
        self.save_config();
    }

    pub fn toggle_pause(&mut self) {
        if self.current_path.is_none() {
            if !self.playlist.items.is_empty() {
                self.play_index(0);
            }
            return;
        }
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        let paused = e.get_bool("pause");
        e.set_bool("pause", !paused);
        self.paused = !paused;
    }

    pub fn stop(&mut self) {
        if let Some(path) = self.current_path.clone() {
            self.config.set_resume(&path, self.position, self.duration);
        }
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.command("stop", &[]);
        self.paused = true;
        self.position = 0.0;
        self.save_config();
    }

    pub fn seek_abs(&mut self, secs: f64) {
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.command("seek", &[&format!("{secs:.3}"), "absolute", "exact"]);
    }

    pub fn seek_rel(&mut self, secs: f64) {
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.command("seek", &[&format!("{secs:.3}"), "relative", "exact"]);
    }

    pub fn set_volume(&mut self, volume: f64) {
        self.config.volume = volume.clamp(0.0, 150.0);
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.set_f64("volume", self.config.volume);
        if self.config.volume > 0.0 && self.config.muted {
            self.config.muted = false;
            e.set_bool("mute", false);
        }
    }

    pub fn toggle_mute(&mut self) {
        self.config.muted = !self.config.muted;
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.set_bool("mute", self.config.muted);
    }

    pub fn set_speed(&mut self, speed: f64) {
        self.config.speed = speed.clamp(0.25, 3.0);
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.set_f64("speed", self.config.speed);
        self.set_status(format!("Speed {:.2}x", self.config.speed));
    }

    pub fn next(&mut self, auto: bool) {
        if let Some(idx) = self.playlist.advance(auto) {
            self.play_index(idx);
        } else {
            self.paused = true;
            self.set_status("End of playlist");
        }
    }

    pub fn previous(&mut self) {
        // PotPlayer behaviour: restart current if well into it.
        if self.position > 3.0 {
            self.seek_abs(0.0);
            return;
        }
        if let Some(idx) = self.playlist.previous() {
            self.play_index(idx);
        }
    }

    pub fn load_subtitle(&mut self, path: &str) {
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.command("sub-add", &[path, "select"]);
        self.set_status(format!("Subtitle: {}", media::title_for_path(path)));
    }

    pub fn screenshot(&mut self) {
        let dir = if self.config.screenshot_dir.is_empty() {
            directories::UserDirs::new()
                .and_then(|u| u.picture_dir().map(|p| p.to_path_buf()))
                .unwrap_or_else(|| self.config_dir.clone())
        } else {
            PathBuf::from(&self.config.screenshot_dir)
        };
        let _ = std::fs::create_dir_all(&dir);
        let stamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let file = dir.join(format!(
            "omniplayer_{}_{}.png",
            media::title_for_path(self.current_path.as_deref().unwrap_or("frame")),
            stamp
        ));
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        e.command("screenshot-to-file", &[&file.to_string_lossy(), "video"]);
        self.set_status(format!("Saved {}", file.display()));
    }

    pub fn cycle_ab_repeat(&mut self) {
        let engine = self.engine.clone();
        let e = engine.lock().unwrap();
        if self.ab_a.is_none() {
            self.ab_a = Some(self.position);
            e.set_f64("ab-loop-a", self.position);
            self.set_status(format!("A-B repeat: A = {}", format_time(self.position)));
        } else if self.ab_b.is_none() {
            self.ab_b = Some(self.position);
            e.set_f64("ab-loop-b", self.position);
            self.set_status(format!(
                "A-B repeat: {} -> {}",
                format_time(self.ab_a.unwrap()),
                format_time(self.position)
            ));
        } else {
            self.ab_a = None;
            self.ab_b = None;
            e.set_str("ab-loop-a", "no");
            e.set_str("ab-loop-b", "no");
            self.set_status("A-B repeat cleared");
        }
    }

    pub fn add_bookmark(&mut self) {
        let Some(path) = self.current_path.clone() else {
            return;
        };
        let list = self.config.bookmarks.entry(path).or_default();
        if omniplayer_core::bookmarks::add_bookmark(list, self.position, "") {
            self.set_status(format!("Bookmark at {}", format_time(self.position)));
        } else {
            self.set_status("Bookmark already exists here");
        }
        self.save_config();
    }

    // ------------------------------------------------------------------
    // Engine polling / events
    // ------------------------------------------------------------------

    pub(crate) fn poll_engine(&mut self) {
        let mut end_of_file = false;
        let mut file_loaded = false;
        {
            let engine = self.engine.clone();
            let e = engine.lock().unwrap();
            loop {
                match e.mpv.wait_event(0.0) {
                    Some(Ok(Event::EndFile(reason))) => {
                        if reason == libmpv2::mpv_end_file_reason::Eof {
                            end_of_file = true;
                        }
                    }
                    Some(Ok(Event::FileLoaded)) => file_loaded = true,
                    Some(Ok(ev)) => {
                        if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
                            eprintln!("omniplayer debug: mpv event {ev:?}");
                        }
                    }
                    Some(Err(e)) => {
                        if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
                            eprintln!("omniplayer debug: mpv event error {e:?}");
                        }
                    }
                    None => break,
                }
            }
            self.position = e.get_f64("time-pos");
            self.duration = e.get_f64("duration");
            self.paused = e.get_bool("pause");
            let title = e.get_string("media-title");
            if !title.is_empty() {
                self.title = title;
            }
            self.current_chapter = e.mpv.get_property::<i64>("chapter").unwrap_or(-1);
            if file_loaded || self.last_track_refresh.elapsed() > Duration::from_secs(2) {
                self.tracks = parse_tracks(&e.get_string("track-list"));
                self.chapters = parse_chapters(&e.get_string("chapter-list"));
                self.last_track_refresh = Instant::now();
            }
            if let Some(err) = &e.render_error {
                self.status = err.clone();
                self.status_until = Instant::now() + Duration::from_secs(4);
            }
        }
        if file_loaded {
            self.apply_av_settings();
        }
        if end_of_file {
            if let Some(path) = self.current_path.clone() {
                self.config.resume_positions.remove(&path);
            }
            self.next(true);
        }
        if self.last_periodic_save.elapsed() > Duration::from_secs(5) {
            self.last_periodic_save = Instant::now();
            if let Some(path) = self.current_path.clone() {
                if !self.paused {
                    self.config.set_resume(&path, self.position, self.duration);
                    self.save_config();
                }
            }
        }
    }
}

pub fn scan_folder(dir: &Path) -> Vec<String> {
    let mut out = Vec::new();
    fn walk(dir: &Path, depth: usize, out: &mut Vec<String>) {
        if depth > 3 {
            return;
        }
        if let Ok(entries) = std::fs::read_dir(dir) {
            let mut paths: Vec<PathBuf> = entries.flatten().map(|e| e.path()).collect();
            paths.sort();
            for path in paths {
                if path.is_dir() {
                    walk(&path, depth + 1, out);
                } else {
                    let s = path.to_string_lossy().into_owned();
                    if media::is_media_file(&s) {
                        out.push(s);
                    }
                }
            }
        }
    }
    walk(dir, 0, &mut out);
    out
}
