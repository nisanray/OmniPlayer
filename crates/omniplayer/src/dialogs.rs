//! Dialog windows: preferences, hotkey editor, EQ, video adjustments,
//! bookmarks, open-URL and go-to-time.

use crate::app::OmniApp;
use crate::theme;
use eframe::egui;
use omniplayer_core::equalizer;
use omniplayer_core::hotkeys;
use omniplayer_core::skin::to_hex_color;
use omniplayer_core::timefmt::{format_time, parse_time};

impl OmniApp {
    pub fn show_dialogs(&mut self, ctx: &egui::Context) {
        self.preferences_window(ctx);
        self.hotkeys_window(ctx);
        self.eq_window(ctx);
        self.video_adjust_window(ctx);
        self.bookmarks_window(ctx);
        self.url_window(ctx);
        self.goto_window(ctx);
    }

    fn preferences_window(&mut self, ctx: &egui::Context) {
        if !self.show_preferences {
            return;
        }
        let mut open = true;
        let mut changed = false;
        let mut theme_changed = false;
        let mut av_changed = false;
        egui::Window::new("Preferences")
            .open(&mut open)
            .default_width(560.0)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    for (i, tab) in [
                        "General",
                        "Playback",
                        "Video",
                        "Audio",
                        "Subtitles",
                        "Playlist",
                        "Skins",
                        "Hotkeys",
                    ]
                    .iter()
                    .enumerate()
                    {
                        if ui.selectable_label(self.prefs_tab == i, *tab).clicked() {
                            self.prefs_tab = i;
                        }
                    }
                });
                ui.separator();
                egui::ScrollArea::vertical()
                    .max_height(420.0)
                    .show(ui, |ui| match self.prefs_tab {
                        0 => {
                            changed |= ui
                                .checkbox(&mut self.config.show_toolbar, "Show toolbar")
                                .changed();
                            changed |= ui
                                .checkbox(&mut self.config.show_status_bar, "Show status bar")
                                .changed();
                            ui.horizontal(|ui| {
                                ui.label("UI font size");
                                theme_changed |= ui
                                    .add(egui::Slider::new(&mut self.config.font_size, 10.0..=24.0))
                                    .changed();
                            });
                            ui.horizontal(|ui| {
                                ui.label("UI opacity");
                                theme_changed |= ui
                                    .add(egui::Slider::new(&mut self.config.opacity, 0.3..=1.0))
                                    .changed();
                            });
                            ui.horizontal(|ui| {
                                ui.label("Screenshot folder");
                                changed |= ui
                                    .text_edit_singleline(&mut self.config.screenshot_dir)
                                    .changed();
                                if ui.button("Browse...").clicked() {
                                    if let Some(path) = rfd::FileDialog::new().pick_folder() {
                                        self.config.screenshot_dir =
                                            path.to_string_lossy().into_owned();
                                        changed = true;
                                    }
                                }
                            });
                            ui.label(format!("Config file: {}", self.config_path.display()));
                            ui.label(format!(
                                "User skins folder: {}",
                                self.config_dir.join("skins").display()
                            ));
                        }
                        1 => {
                            changed |= ui
                                .checkbox(
                                    &mut self.config.resume_playback,
                                    "Resume playback position per file",
                                )
                                .changed();
                            changed |= ui
                                .checkbox(
                                    &mut self.config.hwdec,
                                    "Hardware decoding (applies on restart)",
                                )
                                .changed();
                            ui.horizontal(|ui| {
                                ui.label("Seek step (s)");
                                changed |= ui
                                    .add(egui::Slider::new(&mut self.config.seek_step, 1.0..=60.0))
                                    .changed();
                            });
                            ui.horizontal(|ui| {
                                ui.label("Big seek step (s)");
                                changed |= ui
                                    .add(egui::Slider::new(
                                        &mut self.config.seek_step_big,
                                        5.0..=300.0,
                                    ))
                                    .changed();
                            });
                            ui.horizontal(|ui| {
                                ui.label("Default speed");
                                let mut speed = self.config.speed;
                                if ui.add(egui::Slider::new(&mut speed, 0.25..=3.0)).changed() {
                                    self.set_speed(speed);
                                    changed = true;
                                }
                            });
                        }
                        2 => {
                            ui.horizontal(|ui| {
                                ui.label("Aspect ratio");
                                egui::ComboBox::from_id_salt("aspect")
                                    .selected_text(self.config.aspect.clone())
                                    .show_ui(ui, |ui| {
                                        for ratio in
                                            ["auto", "16:9", "4:3", "21:9", "1:1", "stretch"]
                                        {
                                            if ui
                                                .selectable_value(
                                                    &mut self.config.aspect,
                                                    ratio.to_string(),
                                                    ratio,
                                                )
                                                .changed()
                                            {
                                                av_changed = true;
                                                changed = true;
                                            }
                                        }
                                    });
                            });
                            av_changed |= ui
                                .checkbox(&mut self.config.deinterlace, "Deinterlace")
                                .changed();
                            if ui.button("Video adjustments...").clicked() {
                                self.show_video_adjust = true;
                            }
                        }
                        3 => {
                            if ui.button("Equalizer...").clicked() {
                                self.show_eq = true;
                            }
                            av_changed |= ui
                                .checkbox(
                                    &mut self.config.loudnorm,
                                    "Loudness normalization (loudnorm)",
                                )
                                .changed();
                            ui.horizontal(|ui| {
                                ui.label("Audio delay (s)");
                                av_changed |= ui
                                    .add(egui::Slider::new(
                                        &mut self.config.audio_delay,
                                        -5.0..=5.0,
                                    ))
                                    .changed();
                            });
                        }
                        4 => {
                            ui.horizontal(|ui| {
                                ui.label("Font size");
                                av_changed |= ui
                                    .add(egui::Slider::new(
                                        &mut self.config.sub_font_size,
                                        20..=120,
                                    ))
                                    .changed();
                            });
                            ui.horizontal(|ui| {
                                ui.label("Position (0 top - 100 bottom)");
                                av_changed |= ui
                                    .add(egui::Slider::new(&mut self.config.sub_pos, 0..=150))
                                    .changed();
                            });
                            ui.horizontal(|ui| {
                                ui.label("Color");
                                let mut rgb =
                                    theme::color(&self.config.sub_color, egui::Color32::WHITE);
                                if ui.color_edit_button_srgba(&mut rgb).changed() {
                                    self.config.sub_color =
                                        to_hex_color((rgb.r(), rgb.g(), rgb.b()));
                                    av_changed = true;
                                }
                                ui.label(self.config.sub_color.clone());
                            });
                            ui.horizontal(|ui| {
                                ui.label("Delay (s)");
                                av_changed |= ui
                                    .add(egui::Slider::new(
                                        &mut self.config.sub_delay,
                                        -10.0..=10.0,
                                    ))
                                    .changed();
                            });
                        }
                        5 => {
                            changed |= ui
                                .checkbox(&mut self.config.playlist_visible, "Show playlist panel")
                                .changed();
                            let mut shuffle = self.playlist.shuffle;
                            if ui.checkbox(&mut shuffle, "Shuffle").changed() {
                                self.playlist.shuffle = shuffle;
                                changed = true;
                            }
                            ui.horizontal(|ui| {
                                ui.label("Repeat");
                                egui::ComboBox::from_id_salt("repeat")
                                    .selected_text(self.playlist.repeat.label())
                                    .show_ui(ui, |ui| {
                                        for mode in [
                                            omniplayer_core::playlist::RepeatMode::Off,
                                            omniplayer_core::playlist::RepeatMode::All,
                                            omniplayer_core::playlist::RepeatMode::One,
                                        ] {
                                            if ui
                                                .selectable_value(
                                                    &mut self.playlist.repeat,
                                                    mode,
                                                    mode.label(),
                                                )
                                                .changed()
                                            {
                                                changed = true;
                                            }
                                        }
                                    });
                            });
                        }
                        6 => {
                            let skins = self.skins.clone();
                            for skin in &skins {
                                ui.horizontal(|ui| {
                                    let accent =
                                        theme::color(&skin.colors.accent, egui::Color32::GRAY);
                                    let (rect, _) = ui.allocate_exact_size(
                                        egui::vec2(18.0, 18.0),
                                        egui::Sense::hover(),
                                    );
                                    ui.painter().rect_filled(rect, 4.0, accent);
                                    if ui
                                        .selectable_label(
                                            self.config.skin_id == skin.id,
                                            format!("{} - {}", skin.name, skin.description),
                                        )
                                        .clicked()
                                    {
                                        self.config.skin_id = skin.id.clone();
                                        theme_changed = true;
                                        changed = true;
                                    }
                                });
                            }
                            ui.separator();
                            ui.horizontal(|ui| {
                                ui.label("Accent override");
                                let skin_accent = self.current_skin().colors.accent;
                                let mut rgb = theme::color(
                                    if self.config.accent_override.is_empty() {
                                        &skin_accent
                                    } else {
                                        &self.config.accent_override
                                    },
                                    egui::Color32::GRAY,
                                );
                                if ui.color_edit_button_srgba(&mut rgb).changed() {
                                    self.config.accent_override =
                                        to_hex_color((rgb.r(), rgb.g(), rgb.b()));
                                    theme_changed = true;
                                    changed = true;
                                }
                                if ui.button("Use skin accent").clicked() {
                                    self.config.accent_override.clear();
                                    theme_changed = true;
                                    changed = true;
                                }
                            });
                            ui.label(
                                "Make your own skin: copy a JSON file from the repo's \
                                 skins/ folder into the user skins folder, edit colors, \
                                 restart OmniPlayer.",
                            );
                        }
                        _ => {
                            ui.label("Remap every action in the hotkey editor.");
                            if ui.button("Open hotkey editor...").clicked() {
                                self.show_hotkeys = true;
                            }
                        }
                    });
            });
        self.show_preferences = open;
        if av_changed {
            self.apply_av_settings();
            changed = true;
        }
        if theme_changed {
            self.theme_dirty = true;
        }
        if changed {
            self.save_config();
        }
    }

    fn hotkeys_window(&mut self, ctx: &egui::Context) {
        if !self.show_hotkeys {
            return;
        }
        let mut open = true;
        let conflicts = hotkeys::find_conflicts(&self.hotkeys);
        egui::Window::new("Hotkey editor")
            .open(&mut open)
            .default_width(520.0)
            .show(ctx, |ui| {
                if !conflicts.is_empty() {
                    for (key, actions) in &conflicts {
                        ui.colored_label(
                            egui::Color32::from_rgb(255, 120, 120),
                            format!("Conflict: {key} bound to {}", actions.join(", ")),
                        );
                    }
                    ui.separator();
                }
                if let Some(action) = &self.capture_hotkey {
                    ui.colored_label(
                        egui::Color32::from_rgb(255, 200, 80),
                        format!("Press a key for '{action}'... (Escape cancels)"),
                    );
                }
                egui::ScrollArea::vertical()
                    .max_height(440.0)
                    .show(ui, |ui| {
                        egui::Grid::new("hotkeys_grid")
                            .num_columns(4)
                            .striped(true)
                            .show(ui, |ui| {
                                for (id, label, _default) in hotkeys::ACTIONS {
                                    ui.label(*label);
                                    let binding =
                                        self.hotkeys.get(*id).cloned().unwrap_or_default();
                                    let conflicted = conflicts.contains_key(&binding);
                                    let text = if binding.is_empty() {
                                        "(unbound)".to_string()
                                    } else {
                                        binding
                                    };
                                    if conflicted {
                                        ui.colored_label(
                                            egui::Color32::from_rgb(255, 120, 120),
                                            text,
                                        );
                                    } else {
                                        ui.label(text);
                                    }
                                    if ui.button("Set").clicked() {
                                        self.capture_hotkey = Some(id.to_string());
                                    }
                                    if ui.button("Clear").clicked() {
                                        self.hotkeys.insert(id.to_string(), String::new());
                                        self.config.hotkeys.insert(id.to_string(), String::new());
                                        self.save_config();
                                    }
                                    ui.end_row();
                                }
                            });
                    });
                ui.separator();
                if ui.button("Reset all to defaults").clicked() {
                    self.hotkeys = hotkeys::default_hotkeys();
                    self.config.hotkeys.clear();
                    self.save_config();
                }
            });
        self.show_hotkeys = open;
        if !open {
            self.capture_hotkey = None;
        }
    }

    fn eq_window(&mut self, ctx: &egui::Context) {
        if !self.show_eq {
            return;
        }
        let mut open = true;
        let mut changed = false;
        egui::Window::new("Equalizer")
            .open(&mut open)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.label("Preset");
                    egui::ComboBox::from_id_salt("eq_preset")
                        .selected_text(self.config.eq_preset.clone())
                        .show_ui(ui, |ui| {
                            for (name, bands) in equalizer::PRESETS {
                                if ui
                                    .selectable_label(self.config.eq_preset == *name, *name)
                                    .clicked()
                                {
                                    self.config.eq_preset = name.to_string();
                                    self.config.eq_bands = *bands;
                                    changed = true;
                                }
                            }
                        });
                    if ui.button("Flat").clicked() {
                        self.config.eq_bands = [0.0; 10];
                        self.config.eq_preset = "Flat".to_string();
                        changed = true;
                    }
                });
                ui.horizontal(|ui| {
                    for i in 0..10 {
                        ui.vertical(|ui| {
                            let mut gain = self.config.eq_bands[i];
                            let slider = egui::Slider::new(
                                &mut gain,
                                equalizer::MIN_GAIN..=equalizer::MAX_GAIN,
                            )
                            .vertical()
                            .show_value(false);
                            if ui.add_sized([36.0, 160.0], slider).changed() {
                                self.config.eq_bands[i] = gain;
                                self.config.eq_preset = "Custom".to_string();
                                changed = true;
                            }
                            ui.label(equalizer::BAND_LABELS[i]);
                            ui.label(format!("{gain:+.0}"));
                        });
                    }
                });
                changed |= ui
                    .checkbox(&mut self.config.loudnorm, "Loudness normalization")
                    .changed();
            });
        self.show_eq = open;
        if changed {
            self.apply_av_settings();
            self.save_config();
        }
    }

    fn video_adjust_window(&mut self, ctx: &egui::Context) {
        if !self.show_video_adjust {
            return;
        }
        let mut open = true;
        let mut changed = false;
        egui::Window::new("Video adjustments")
            .open(&mut open)
            .show(ctx, |ui| {
                let va = &mut self.config.video_adjust;
                for (label, value) in [
                    ("Brightness", &mut va.brightness),
                    ("Contrast", &mut va.contrast),
                    ("Saturation", &mut va.saturation),
                    ("Hue", &mut va.hue),
                    ("Gamma", &mut va.gamma),
                ] {
                    ui.horizontal(|ui| {
                        ui.label(label);
                        changed |= ui.add(egui::Slider::new(value, -100..=100)).changed();
                    });
                }
                ui.horizontal(|ui| {
                    ui.label("Sharpness");
                    changed |= ui
                        .add(egui::Slider::new(&mut va.sharpness, 0.0..=2.0))
                        .changed();
                });
                if ui.button("Reset").clicked() {
                    self.config.video_adjust = Default::default();
                    changed = true;
                }
            });
        self.show_video_adjust = open;
        if changed {
            self.apply_av_settings();
            self.save_config();
        }
    }

    fn bookmarks_window(&mut self, ctx: &egui::Context) {
        if !self.show_bookmarks {
            return;
        }
        let mut open = true;
        let mut jump: Option<f64> = None;
        let mut remove: Option<usize> = None;
        egui::Window::new("Bookmarks")
            .open(&mut open)
            .default_width(380.0)
            .show(ctx, |ui| {
                let Some(path) = self.current_path.clone() else {
                    ui.label("No file playing.");
                    return;
                };
                if ui.button("Add bookmark at current position").clicked() {
                    self.add_bookmark();
                }
                ui.separator();
                let list = self
                    .config
                    .bookmarks
                    .get(&path)
                    .cloned()
                    .unwrap_or_default();
                if list.is_empty() {
                    ui.label("No bookmarks for this file yet.");
                }
                for (i, bookmark) in list.iter().enumerate() {
                    ui.horizontal(|ui| {
                        if ui.button(format_time(bookmark.time)).clicked() {
                            jump = Some(bookmark.time);
                        }
                        ui.label(if bookmark.label.is_empty() {
                            "(no label)"
                        } else {
                            &bookmark.label
                        });
                        if ui.button("Delete").clicked() {
                            remove = Some(i);
                        }
                    });
                }
            });
        self.show_bookmarks = open;
        if let Some(time) = jump {
            self.seek_abs(time);
        }
        if let Some(index) = remove {
            if let Some(path) = self.current_path.clone() {
                if let Some(list) = self.config.bookmarks.get_mut(&path) {
                    omniplayer_core::bookmarks::remove_bookmark(list, index);
                }
                self.save_config();
            }
        }
    }

    fn url_window(&mut self, ctx: &egui::Context) {
        if !self.show_url {
            return;
        }
        let mut open = true;
        let mut submit = false;
        let mut cancel = false;
        egui::Window::new("Open URL")
            .open(&mut open)
            .default_width(480.0)
            .show(ctx, |ui| {
                ui.label("Stream or video URL (mpv + yt-dlp handles most sites):");
                let edit = ui.text_edit_singleline(&mut self.url_text);
                if edit.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                    submit = true;
                }
                ui.horizontal(|ui| {
                    if ui.button("Open").clicked() {
                        submit = true;
                    }
                    if ui.button("Cancel").clicked() {
                        cancel = true;
                    }
                });
            });
        if cancel {
            open = false;
        }
        if submit && !self.url_text.trim().is_empty() {
            let url = self.url_text.trim().to_string();
            self.url_text.clear();
            open = false;
            self.open_paths(vec![url]);
        }
        self.show_url = open;
    }

    fn goto_window(&mut self, ctx: &egui::Context) {
        if !self.show_goto {
            return;
        }
        let mut open = true;
        let mut submit = false;
        egui::Window::new("Go to time")
            .open(&mut open)
            .show(ctx, |ui| {
                ui.label("Examples: 90, 1:30, 1:02:03, 1m30s");
                let edit = ui.text_edit_singleline(&mut self.goto_text);
                if edit.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                    submit = true;
                }
                if ui.button("Go").clicked() {
                    submit = true;
                }
            });
        if submit {
            if let Some(secs) = parse_time(&self.goto_text) {
                self.seek_abs(secs);
                open = false;
            } else {
                self.set_status("Could not parse that time");
            }
        }
        self.show_goto = open;
    }
}
