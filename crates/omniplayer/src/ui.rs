//! egui layout: menu bar, toolbar, video area, transport, playlist, status.

use crate::app::OmniApp;
use crate::engine::paint_callback;
use crate::theme;
use eframe::egui;
use omniplayer_core::hotkeys;
use omniplayer_core::media;
use omniplayer_core::timefmt::format_time;
use std::time::Duration;

impl eframe::App for OmniApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.ui(ctx);
    }

    fn on_exit(&mut self, _gl: Option<&eframe::glow::Context>) {
        if let Some(path) = self.current_path.clone() {
            self.config.set_resume(&path, self.position, self.duration);
        }
        self.save_config();
    }

    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        [0.0, 0.0, 0.0, 1.0]
    }
}

impl OmniApp {
    fn ui(&mut self, ctx: &egui::Context) {
        if self.theme_dirty {
            let skin = self.current_skin();
            theme::apply_skin(
                ctx,
                &skin,
                &self.config.accent_override,
                self.config.opacity,
                self.config.font_size,
            );
            self.theme_dirty = false;
        }

        // Smoke-test mode (headless verification): after N seconds, capture
        // the window to a PPM and close. Enabled via env in main.rs.
        self.handle_smoke(ctx);

        if !self.pending_open.is_empty() {
            let files = std::mem::take(&mut self.pending_open);
            self.open_paths(files);
        }

        // Drag & drop
        let dropped: Vec<String> = ctx.input(|i| {
            i.raw
                .dropped_files
                .iter()
                .filter_map(|f| f.path.as_ref().map(|p| p.to_string_lossy().into_owned()))
                .collect()
        });
        if !dropped.is_empty() {
            self.open_paths(dropped);
        }

        self.handle_keys(ctx);
        self.poll_engine();

        // Track window geometry for next launch.
        if !self.fullscreen && !self.mini {
            if let Some(rect) = ctx.input(|i| i.viewport().inner_rect) {
                self.config.window_size = [rect.width(), rect.height()];
            }
            if let Some(rect) = ctx.input(|i| i.viewport().outer_rect) {
                self.config.window_pos = Some([rect.min.x, rect.min.y]);
            }
        }
        if let Some(fs) = ctx.input(|i| i.viewport().fullscreen) {
            self.fullscreen = fs;
        }

        let show_chrome = !self.mini && !self.fullscreen;
        if show_chrome {
            egui::TopBottomPanel::top("menu_bar").show(ctx, |ui| {
                egui::menu::bar(ui, |ui| self.menu_bar(ui, ctx));
            });
            if self.config.show_toolbar {
                egui::TopBottomPanel::top("toolbar").show(ctx, |ui| {
                    ui.horizontal(|ui| self.toolbar(ui, ctx));
                });
            }
        }

        egui::TopBottomPanel::bottom("transport").show(ctx, |ui| {
            self.transport(ui, ctx);
            if self.config.show_status_bar && !self.mini {
                self.status_bar(ui);
            }
        });

        if self.config.playlist_visible && show_chrome {
            egui::SidePanel::right("playlist")
                .resizable(true)
                .default_width(self.config.playlist_width)
                .width_range(160.0..=600.0)
                .show(ctx, |ui| self.playlist_panel(ui));
        }

        let video_bg = theme::color(
            &self.current_skin().colors.video_background,
            egui::Color32::BLACK,
        );
        egui::CentralPanel::default()
            .frame(egui::Frame::default().fill(video_bg))
            .show(ctx, |ui| self.video_area(ui, ctx));

        self.show_dialogs(ctx);

        // Keep the clock/seek bar moving even when mpv sends no frames.
        ctx.request_repaint_after(Duration::from_millis(250));
    }

    fn handle_smoke(&mut self, ctx: &egui::Context) {
        let Some(smoke) = &self.smoke else { return };
        // Screenshot reply?
        let image = ctx.input(|i| {
            i.events.iter().find_map(|e| match e {
                egui::Event::Screenshot { image, .. } => Some(image.clone()),
                _ => None,
            })
        });
        if let Some(image) = image {
            if let Some(path) = &smoke.shot_path {
                let [w, h] = image.size;
                let mut ppm = format!("P6\n{w} {h}\n255\n").into_bytes();
                for px in &image.pixels {
                    ppm.extend_from_slice(&[px.r(), px.g(), px.b()]);
                }
                let _ = std::fs::write(path, ppm);
                eprintln!(
                    "omniplayer smoke: screenshot {}x{} -> {}",
                    w,
                    h,
                    path.display()
                );
            }
            eprintln!(
                "omniplayer smoke: title={:?} position={:.2} duration={:.2} paused={}",
                self.title, self.position, self.duration, self.paused
            );
            if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
                let engine = self.engine.clone();
                let e = engine.lock().unwrap();
                for prop in [
                    "width",
                    "height",
                    "dwidth",
                    "dheight",
                    "video-params/aspect",
                    "video-aspect-override",
                    "keepaspect",
                    "panscan",
                    "video-zoom",
                    "hwdec-current",
                    "current-vo",
                ] {
                    eprintln!(
                        "omniplayer debug: {prop} = {:?}",
                        e.mpv.get_property::<String>(prop)
                    );
                }
            }
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            return;
        }
        if self.started.elapsed().as_secs_f64() >= smoke.after_secs && !self.smoke_shot_requested {
            self.smoke_shot_requested = true;
            if smoke.shot_path.is_some() {
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::default()));
            } else {
                eprintln!(
                    "omniplayer smoke: title={:?} position={:.2} duration={:.2} paused={}",
                    self.title, self.position, self.duration, self.paused
                );
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }
    }

    // ------------------------------------------------------------------
    fn menu_bar(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        ui.menu_button("Open", |ui| {
            if ui.button("Open file(s)...  Ctrl+O").clicked() {
                ui.close_menu();
                self.open_file_dialog();
            }
            if ui.button("Open folder...  Ctrl+Shift+O").clicked() {
                ui.close_menu();
                self.open_folder_dialog();
            }
            if ui.button("Open URL...  Ctrl+U").clicked() {
                ui.close_menu();
                self.show_url = true;
            }
            ui.separator();
            ui.menu_button("Recent files", |ui| {
                let recent = self.config.recent_files.clone();
                if recent.is_empty() {
                    ui.label("(empty)");
                }
                for path in recent {
                    if ui.button(media::title_for_path(&path)).clicked() {
                        ui.close_menu();
                        self.open_paths(vec![path]);
                    }
                }
            });
            ui.separator();
            if ui.button("Preferences...  Ctrl+,").clicked() {
                ui.close_menu();
                self.show_preferences = true;
            }
            if ui.button("Quit  Ctrl+Q").clicked() {
                ui.close_menu();
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        });

        ui.menu_button("Playback", |ui| {
            if ui
                .button(if self.paused {
                    "Play  Space"
                } else {
                    "Pause  Space"
                })
                .clicked()
            {
                ui.close_menu();
                self.toggle_pause();
            }
            if ui.button("Stop  S").clicked() {
                ui.close_menu();
                self.stop();
            }
            if ui.button("Next  PageDown").clicked() {
                ui.close_menu();
                self.next(false);
            }
            if ui.button("Previous  PageUp").clicked() {
                ui.close_menu();
                self.previous();
            }
            ui.separator();
            ui.menu_button("Speed", |ui| {
                for speed in [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0] {
                    let selected = (self.config.speed - speed).abs() < 0.01;
                    if ui.selectable_label(selected, format!("{speed}x")).clicked() {
                        ui.close_menu();
                        self.set_speed(speed);
                    }
                }
            });
            if ui.button("A-B repeat  R").clicked() {
                ui.close_menu();
                self.cycle_ab_repeat();
            }
            if ui.button("Go to time...").clicked() {
                ui.close_menu();
                self.show_goto = true;
            }
            ui.separator();
            if ui.button("Add bookmark  Ctrl+B").clicked() {
                ui.close_menu();
                self.add_bookmark();
            }
            if ui.button("Bookmarks...  B").clicked() {
                ui.close_menu();
                self.show_bookmarks = true;
            }
            if !self.chapters.is_empty() {
                ui.separator();
                ui.menu_button("Chapters", |ui| {
                    let chapters = self.chapters.clone();
                    for (i, chapter) in chapters.iter().enumerate() {
                        let label = format!("{}  {}", format_time(chapter.time), chapter.title);
                        if ui
                            .selectable_label(self.current_chapter == i as i64, label)
                            .clicked()
                        {
                            ui.close_menu();
                            let engine = self.engine.clone();
                            let e = engine.lock().unwrap();
                            e.set_i64("chapter", i as i64);
                        }
                    }
                });
            }
        });

        ui.menu_button("Video", |ui| {
            if ui.button("Fullscreen  F").clicked() {
                ui.close_menu();
                self.set_fullscreen(ctx, !self.fullscreen);
            }
            if ui.button("Mini mode  Ctrl+M").clicked() {
                ui.close_menu();
                self.set_mini(ctx, !self.mini);
            }
            let mut on_top = self.config.always_on_top;
            if ui.checkbox(&mut on_top, "Always on top  T").changed() {
                self.set_always_on_top(ctx, on_top);
            }
            ui.separator();
            ui.menu_button("Aspect ratio", |ui| {
                for ratio in ["auto", "16:9", "4:3", "21:9", "1:1", "stretch"] {
                    if ui
                        .selectable_label(self.config.aspect == ratio, ratio)
                        .clicked()
                    {
                        ui.close_menu();
                        self.config.aspect = ratio.to_string();
                        self.apply_av_settings();
                        self.save_config();
                    }
                }
            });
            let mut deinterlace = self.config.deinterlace;
            if ui.checkbox(&mut deinterlace, "Deinterlace").changed() {
                self.config.deinterlace = deinterlace;
                self.apply_av_settings();
                self.save_config();
            }
            if ui.button("Video adjustments...").clicked() {
                ui.close_menu();
                self.show_video_adjust = true;
            }
            if ui.button("Capture frame  Ctrl+E").clicked() {
                ui.close_menu();
                self.screenshot();
            }
        });

        ui.menu_button("Audio", |ui| {
            self.track_menu(ui, "audio", "aid");
            ui.separator();
            if ui.button("Equalizer...").clicked() {
                ui.close_menu();
                self.show_eq = true;
            }
            ui.horizontal(|ui| {
                ui.label("Audio delay");
                if ui.button("-0.1s").clicked() {
                    self.config.audio_delay -= 0.1;
                    self.apply_av_settings();
                }
                ui.label(format!("{:.1}s", self.config.audio_delay));
                if ui.button("+0.1s").clicked() {
                    self.config.audio_delay += 0.1;
                    self.apply_av_settings();
                }
            });
        });

        ui.menu_button("Subtitles", |ui| {
            self.track_menu(ui, "sub", "sid");
            ui.separator();
            if ui.button("Load subtitle file...").clicked() {
                ui.close_menu();
                if let Some(path) = rfd::FileDialog::new()
                    .add_filter("Subtitles", media::SUBTITLE_EXTENSIONS)
                    .pick_file()
                {
                    self.load_subtitle(&path.to_string_lossy());
                }
            }
            ui.horizontal(|ui| {
                ui.label("Delay");
                if ui.button("-0.1s").clicked() {
                    self.config.sub_delay -= 0.1;
                    self.apply_av_settings();
                }
                ui.label(format!("{:.1}s", self.config.sub_delay));
                if ui.button("+0.1s").clicked() {
                    self.config.sub_delay += 0.1;
                    self.apply_av_settings();
                }
            });
        });

        ui.menu_button("Playlist", |ui| {
            let mut visible = self.config.playlist_visible;
            if ui.checkbox(&mut visible, "Show playlist  P").changed() {
                self.config.playlist_visible = visible;
                self.save_config();
            }
            if ui.button("Add files...").clicked() {
                ui.close_menu();
                self.open_file_dialog();
            }
            if ui.button("Clear playlist").clicked() {
                ui.close_menu();
                self.playlist.clear();
            }
            ui.separator();
            if ui.button(self.playlist.repeat.label()).clicked() {
                ui.close_menu();
                self.playlist.repeat = self.playlist.repeat.next();
                self.save_config();
            }
            let mut shuffle = self.playlist.shuffle;
            if ui.checkbox(&mut shuffle, "Shuffle").changed() {
                self.playlist.shuffle = shuffle;
                self.save_config();
            }
            ui.separator();
            if ui.button("Save playlist (.m3u)...").clicked() {
                ui.close_menu();
                self.save_playlist_dialog();
            }
            if ui.button("Load playlist...").clicked() {
                ui.close_menu();
                if let Some(path) = rfd::FileDialog::new()
                    .add_filter("Playlists", media::PLAYLIST_EXTENSIONS)
                    .pick_file()
                {
                    self.load_playlist_file(&path.to_string_lossy());
                }
            }
        });

        ui.menu_button("Tools", |ui| {
            if ui.button("Preferences...").clicked() {
                ui.close_menu();
                self.show_preferences = true;
            }
            if ui.button("Hotkey editor...").clicked() {
                ui.close_menu();
                self.show_hotkeys = true;
            }
            ui.menu_button("Skin", |ui| {
                let skins = self.skins.clone();
                for skin in skins {
                    if ui
                        .selectable_label(self.config.skin_id == skin.id, &skin.name)
                        .clicked()
                    {
                        ui.close_menu();
                        self.config.skin_id = skin.id.clone();
                        self.theme_dirty = true;
                        self.save_config();
                    }
                }
            });
        });

        ui.menu_button("Help", |ui| {
            ui.label(format!("OmniPlayer {}", env!("CARGO_PKG_VERSION")));
            ui.label("Open-source PotPlayer alternative (Rust + egui + libmpv)");
            ui.hyperlink_to(
                "github.com/nisanray/OmniPlayer",
                "https://github.com/nisanray/OmniPlayer",
            );
        });
    }

    fn track_menu(&mut self, ui: &mut egui::Ui, kind: &str, property: &str) {
        let tracks: Vec<_> = self
            .tracks
            .iter()
            .filter(|t| t.kind == kind)
            .cloned()
            .collect();
        if kind == "sub" {
            let any_selected = tracks.iter().any(|t| t.selected);
            if ui.selectable_label(!any_selected, "Off").clicked() {
                ui.close_menu();
                let engine = self.engine.clone();
                let e = engine.lock().unwrap();
                e.set_str(property, "no");
            }
        }
        if tracks.is_empty() {
            ui.label("(no tracks)");
        }
        for track in tracks {
            if ui.selectable_label(track.selected, track.label()).clicked() {
                ui.close_menu();
                let engine = self.engine.clone();
                let e = engine.lock().unwrap();
                e.set_i64(property, track.id);
            }
        }
    }

    fn toolbar(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        if ui.button("Open").clicked() {
            self.open_file_dialog();
        }
        if ui.button("URL").clicked() {
            self.show_url = true;
        }
        ui.separator();
        if ui.button("Playlist").clicked() {
            self.config.playlist_visible = !self.config.playlist_visible;
            self.save_config();
        }
        if ui.button("Capture").clicked() {
            self.screenshot();
        }
        if ui.button("Equalizer").clicked() {
            self.show_eq = true;
        }
        if ui.button("Bookmarks").clicked() {
            self.show_bookmarks = true;
        }
        ui.separator();
        if ui.button("Mini").clicked() {
            self.set_mini(ctx, true);
        }
        if ui.button("Fullscreen").clicked() {
            self.set_fullscreen(ctx, true);
        }
        if ui.button("Preferences").clicked() {
            self.show_preferences = true;
        }
    }

    // ------------------------------------------------------------------
    fn video_area(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        let rect = ui.available_rect_before_wrap();
        let response = ui.allocate_rect(rect, egui::Sense::click_and_drag());
        ui.painter().add(paint_callback(self.engine.clone(), rect));

        if self.current_path.is_none() {
            ui.painter().text(
                rect.center(),
                egui::Align2::CENTER_CENTER,
                "OmniPlayer\n\nDrop media files here, or press Ctrl+O to open",
                egui::FontId::proportional(20.0),
                egui::Color32::from_gray(170),
            );
        } else if self.paused {
            ui.painter().text(
                rect.center(),
                egui::Align2::CENTER_CENTER,
                "Paused",
                egui::FontId::proportional(28.0),
                egui::Color32::from_rgba_unmultiplied(255, 255, 255, 160),
            );
        }

        if response.double_clicked() {
            self.set_fullscreen(ctx, !self.fullscreen);
        } else if response.clicked() {
            self.toggle_pause();
        }
        // Mouse wheel over video = volume (PotPlayer style).
        if response.hovered() {
            let scroll = ctx.input(|i| i.smooth_scroll_delta.y);
            if scroll.abs() > 0.5 {
                let volume = self.config.volume + scroll.signum() as f64 * 5.0;
                self.set_volume(volume);
                self.set_status(format!("Volume {:.0}%", self.config.volume));
            }
        }

        response.context_menu(|ui| {
            if ui
                .button(if self.paused { "Play" } else { "Pause" })
                .clicked()
            {
                ui.close_menu();
                self.toggle_pause();
            }
            if ui.button("Stop").clicked() {
                ui.close_menu();
                self.stop();
            }
            if ui.button("Next").clicked() {
                ui.close_menu();
                self.next(false);
            }
            if ui.button("Previous").clicked() {
                ui.close_menu();
                self.previous();
            }
            ui.separator();
            if ui.button("Open file(s)...").clicked() {
                ui.close_menu();
                self.open_file_dialog();
            }
            if ui.button("Capture frame").clicked() {
                ui.close_menu();
                self.screenshot();
            }
            if ui.button("A-B repeat").clicked() {
                ui.close_menu();
                self.cycle_ab_repeat();
            }
            if ui.button("Add bookmark").clicked() {
                ui.close_menu();
                self.add_bookmark();
            }
            ui.separator();
            if ui.button("Fullscreen").clicked() {
                ui.close_menu();
                self.set_fullscreen(ctx, !self.fullscreen);
            }
            if ui.button("Mini mode").clicked() {
                ui.close_menu();
                self.set_mini(ctx, !self.mini);
            }
            if ui.button("Preferences...").clicked() {
                ui.close_menu();
                self.show_preferences = true;
            }
        });
    }

    fn transport(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        ui.horizontal(|ui| {
            ui.label(format_time(self.position));
            let duration = self.duration.max(1.0);
            let mut pos = self.position.clamp(0.0, duration);
            ui.spacing_mut().slider_width = (ui.available_width() - 90.0).max(80.0);
            let seek = ui.add_sized(
                [ui.available_width() - 90.0, 20.0],
                egui::Slider::new(&mut pos, 0.0..=duration).show_value(false),
            );
            if seek.changed() && (seek.dragged() || seek.drag_stopped()) {
                self.seek_abs(pos);
            }
            ui.label(format_time(self.duration));
        });
        ui.horizontal(|ui| {
            if ui.button("|<").on_hover_text("Previous").clicked() {
                self.previous();
            }
            if ui
                .button(if self.paused { "Play" } else { "Pause" })
                .clicked()
            {
                self.toggle_pause();
            }
            if ui.button("Stop").clicked() {
                self.stop();
            }
            if ui.button(">|").on_hover_text("Next").clicked() {
                self.next(false);
            }
            ui.separator();
            if ui
                .button(if self.config.muted { "Unmute" } else { "Mute" })
                .clicked()
            {
                self.toggle_mute();
            }
            let mut volume = self.config.volume;
            let vol = ui.add_sized(
                [110.0, 20.0],
                egui::Slider::new(&mut volume, 0.0..=150.0).show_value(false),
            );
            if vol.changed() {
                self.set_volume(volume);
            }
            ui.label(format!("{:.0}%", self.config.volume));
            ui.separator();
            if ui.button("-").on_hover_text("Speed down (X)").clicked() {
                self.set_speed(self.config.speed - 0.25);
            }
            ui.label(format!("{:.2}x", self.config.speed));
            if ui.button("+").on_hover_text("Speed up (C)").clicked() {
                self.set_speed(self.config.speed + 0.25);
            }
            ui.separator();
            if ui
                .selectable_label(self.playlist.shuffle, "Shuffle")
                .clicked()
            {
                self.playlist.shuffle = !self.playlist.shuffle;
                self.save_config();
            }
            if ui.button(self.playlist.repeat.label()).clicked() {
                self.playlist.repeat = self.playlist.repeat.next();
                self.save_config();
            }
            if self.mini {
                if ui.button("Exit mini").clicked() {
                    self.set_mini(ctx, false);
                }
            }
            if self.fullscreen {
                if ui.button("Exit fullscreen").clicked() {
                    self.set_fullscreen(ctx, false);
                }
            }
        });
    }

    fn status_bar(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            let status = if std::time::Instant::now() < self.status_until && !self.status.is_empty()
            {
                self.status.clone()
            } else if self.current_path.is_some() {
                format!(
                    "{}  {} / {}",
                    self.title,
                    format_time(self.position),
                    format_time(self.duration)
                )
            } else {
                "Ready".to_string()
            };
            ui.label(status);
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                ui.label("libmpv");
                if self.ab_a.is_some() {
                    ui.label(format!(
                        "A-B: {} - {}",
                        format_time(self.ab_a.unwrap_or(0.0)),
                        self.ab_b.map(format_time).unwrap_or_else(|| "...".into())
                    ));
                }
            });
        });
    }

    fn playlist_panel(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.heading("Playlist");
            ui.label(format!("({})", self.playlist.items.len()));
        });
        ui.horizontal(|ui| {
            if ui.button("Add").clicked() {
                self.open_file_dialog();
            }
            if ui.button("Remove").clicked() {
                if let Some(idx) = self.playlist_selected {
                    self.playlist.remove(idx);
                    self.playlist_selected = None;
                }
            }
            if ui.button("Clear").clicked() {
                self.playlist.clear();
                self.playlist_selected = None;
            }
            if ui.button("Save").clicked() {
                self.save_playlist_dialog();
            }
        });
        ui.separator();
        let items = self.playlist.items.clone();
        let current = self.playlist.current;
        let mut play: Option<usize> = None;
        let mut remove: Option<usize> = None;
        egui::ScrollArea::vertical().show(ui, |ui| {
            for (i, item) in items.iter().enumerate() {
                let prefix = if Some(i) == current { "> " } else { "  " };
                let response = ui.selectable_label(
                    self.playlist_selected == Some(i),
                    format!("{prefix}{}. {}", i + 1, item.title),
                );
                if response.clicked() {
                    self.playlist_selected = Some(i);
                }
                if response.double_clicked() {
                    play = Some(i);
                }
                response.context_menu(|ui| {
                    if ui.button("Play").clicked() {
                        ui.close_menu();
                        play = Some(i);
                    }
                    if ui.button("Remove").clicked() {
                        ui.close_menu();
                        remove = Some(i);
                    }
                });
            }
        });
        if let Some(i) = play {
            self.play_index(i);
        }
        if let Some(i) = remove {
            self.playlist.remove(i);
        }
        self.config.playlist_width = ui.available_width() + 16.0;
    }

    // ------------------------------------------------------------------
    pub fn set_fullscreen(&mut self, ctx: &egui::Context, fullscreen: bool) {
        self.fullscreen = fullscreen;
        ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(fullscreen));
    }

    pub fn set_mini(&mut self, ctx: &egui::Context, mini: bool) {
        if mini == self.mini {
            return;
        }
        self.mini = mini;
        if mini {
            self.prev_size = self.config.window_size;
            ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(egui::vec2(480.0, 320.0)));
            ctx.send_viewport_cmd(egui::ViewportCommand::WindowLevel(
                egui::WindowLevel::AlwaysOnTop,
            ));
        } else {
            ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(egui::vec2(
                self.prev_size[0],
                self.prev_size[1],
            )));
            if !self.config.always_on_top {
                ctx.send_viewport_cmd(egui::ViewportCommand::WindowLevel(
                    egui::WindowLevel::Normal,
                ));
            }
        }
    }

    pub fn set_always_on_top(&mut self, ctx: &egui::Context, on_top: bool) {
        self.config.always_on_top = on_top;
        ctx.send_viewport_cmd(egui::ViewportCommand::WindowLevel(if on_top {
            egui::WindowLevel::AlwaysOnTop
        } else {
            egui::WindowLevel::Normal
        }));
        self.save_config();
    }

    pub fn open_file_dialog(&mut self) {
        let mut extensions: Vec<&str> = Vec::new();
        extensions.extend(media::VIDEO_EXTENSIONS);
        extensions.extend(media::AUDIO_EXTENSIONS);
        extensions.extend(media::PLAYLIST_EXTENSIONS);
        extensions.extend(media::SUBTITLE_EXTENSIONS);
        if let Some(paths) = rfd::FileDialog::new()
            .add_filter("Media", &extensions)
            .add_filter("All files", &["*"])
            .pick_files()
        {
            self.open_paths(
                paths
                    .iter()
                    .map(|p| p.to_string_lossy().into_owned())
                    .collect(),
            );
        }
    }

    pub fn open_folder_dialog(&mut self) {
        if let Some(path) = rfd::FileDialog::new().pick_folder() {
            self.open_paths(vec![path.to_string_lossy().into_owned()]);
        }
    }

    pub fn save_playlist_dialog(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .add_filter("Playlist", &["m3u", "m3u8"])
            .set_file_name("playlist.m3u")
            .save_file()
        {
            match std::fs::write(&path, self.playlist.to_m3u()) {
                Ok(()) => self.set_status(format!("Saved {}", path.display())),
                Err(e) => self.set_status(format!("Save failed: {e}")),
            }
        }
    }

    // ------------------------------------------------------------------
    fn handle_keys(&mut self, ctx: &egui::Context) {
        // Collect pressed keys first, then remove handled ones from egui's
        // queue so e.g. Space doesn't also activate a focused button.
        let pressed: Vec<(egui::Modifiers, egui::Key)> = ctx.input(|i| {
            i.events
                .iter()
                .filter_map(|e| match e {
                    egui::Event::Key {
                        key,
                        pressed: true,
                        modifiers,
                        repeat: false,
                        ..
                    } => Some((*modifiers, *key)),
                    _ => None,
                })
                .collect()
        });
        if pressed.is_empty() {
            return;
        }
        let text_focused = ctx.memory(|m| m.focused().is_some());
        let mut handled: Vec<egui::Key> = Vec::new();
        for (modifiers, key) in pressed {
            let Some(canonical) = canonical_key(modifiers, key) else {
                continue;
            };
            if let Some(action) = self.capture_hotkey.clone() {
                if key == egui::Key::Escape {
                    self.capture_hotkey = None;
                } else {
                    self.hotkeys.insert(action.clone(), canonical.clone());
                    self.config.hotkeys.insert(action, canonical);
                    self.capture_hotkey = None;
                    self.save_config();
                }
                handled.push(key);
                continue;
            }
            if text_focused && key != egui::Key::Escape {
                continue;
            }
            if let Some(action) = hotkeys::action_for_key(&self.hotkeys, &canonical) {
                let action = action.to_string();
                self.handle_action(&action, ctx);
                handled.push(key);
            }
        }
        if !handled.is_empty() {
            ctx.input_mut(|i| {
                i.events.retain(|e| match e {
                    egui::Event::Key { key, .. } => !handled.contains(key),
                    _ => true,
                });
            });
        }
    }

    fn handle_action(&mut self, action: &str, ctx: &egui::Context) {
        match action {
            "play_pause" => self.toggle_pause(),
            "stop" => self.stop(),
            "seek_forward" => self.seek_rel(self.config.seek_step),
            "seek_backward" => self.seek_rel(-self.config.seek_step),
            "seek_forward_big" => self.seek_rel(self.config.seek_step_big),
            "seek_backward_big" => self.seek_rel(-self.config.seek_step_big),
            "volume_up" => {
                self.set_volume(self.config.volume + 5.0);
                self.set_status(format!("Volume {:.0}%", self.config.volume));
            }
            "volume_down" => {
                self.set_volume(self.config.volume - 5.0);
                self.set_status(format!("Volume {:.0}%", self.config.volume));
            }
            "mute" => self.toggle_mute(),
            "fullscreen" => self.set_fullscreen(ctx, !self.fullscreen),
            "exit_fullscreen" => {
                if self.fullscreen {
                    self.set_fullscreen(ctx, false);
                } else if self.mini {
                    self.set_mini(ctx, false);
                }
            }
            "next" => self.next(false),
            "previous" => self.previous(),
            "open_file" => self.open_file_dialog(),
            "open_folder" => self.open_folder_dialog(),
            "open_url" => self.show_url = true,
            "playlist_toggle" => {
                self.config.playlist_visible = !self.config.playlist_visible;
                self.save_config();
            }
            "mini_mode" => self.set_mini(ctx, !self.mini),
            "always_on_top" => {
                let on_top = !self.config.always_on_top;
                self.set_always_on_top(ctx, on_top);
            }
            "screenshot" => self.screenshot(),
            "speed_up" => self.set_speed(self.config.speed + 0.25),
            "speed_down" => self.set_speed(self.config.speed - 0.25),
            "speed_reset" => self.set_speed(1.0),
            "ab_repeat" => self.cycle_ab_repeat(),
            "bookmark_add" => self.add_bookmark(),
            "bookmark_list" => self.show_bookmarks = true,
            "subtitle_delay_minus" => {
                self.config.sub_delay -= 0.1;
                self.apply_av_settings();
                self.set_status(format!("Subtitle delay {:.1}s", self.config.sub_delay));
            }
            "subtitle_delay_plus" => {
                self.config.sub_delay += 0.1;
                self.apply_av_settings();
                self.set_status(format!("Subtitle delay {:.1}s", self.config.sub_delay));
            }
            "audio_delay_minus" => {
                self.config.audio_delay -= 0.1;
                self.apply_av_settings();
                self.set_status(format!("Audio delay {:.1}s", self.config.audio_delay));
            }
            "audio_delay_plus" => {
                self.config.audio_delay += 0.1;
                self.apply_av_settings();
                self.set_status(format!("Audio delay {:.1}s", self.config.audio_delay));
            }
            "preferences" => self.show_preferences = true,
            "quit" => ctx.send_viewport_cmd(egui::ViewportCommand::Close),
            _ => {}
        }
    }
}

/// egui key event -> canonical hotkey string ("Ctrl+Shift+O", "Space", ...).
fn canonical_key(modifiers: egui::Modifiers, key: egui::Key) -> Option<String> {
    let name = match key {
        egui::Key::ArrowLeft => "Left".to_string(),
        egui::Key::ArrowRight => "Right".to_string(),
        egui::Key::ArrowUp => "Up".to_string(),
        egui::Key::ArrowDown => "Down".to_string(),
        egui::Key::Comma => "Comma".to_string(),
        egui::Key::Period => "Period".to_string(),
        egui::Key::Minus => "Minus".to_string(),
        egui::Key::Plus | egui::Key::Equals => "Plus".to_string(),
        egui::Key::OpenBracket => "OpenBracket".to_string(),
        egui::Key::CloseBracket => "CloseBracket".to_string(),
        egui::Key::Semicolon => "Semicolon".to_string(),
        egui::Key::Quote => "Quote".to_string(),
        egui::Key::Slash => "Slash".to_string(),
        egui::Key::Backslash => "Backslash".to_string(),
        egui::Key::Backtick => "Backtick".to_string(),
        other => format!("{other:?}"),
    };
    // Ignore bare modifier-ish keys egui may report.
    if name.starts_with("Shift") || name.starts_with("Control") || name.starts_with("Alt") {
        return None;
    }
    let mut parts: Vec<&str> = Vec::new();
    if modifiers.ctrl || modifiers.mac_cmd {
        parts.push("Ctrl");
    }
    if modifiers.alt {
        parts.push("Alt");
    }
    if modifiers.shift {
        parts.push("Shift");
    }
    let mut out = parts.join("+");
    if !out.is_empty() {
        out.push('+');
    }
    out.push_str(&name);
    Some(hotkeys::normalize_key(&out))
}
