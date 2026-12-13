"""OmniPlayer main window: transport, playlist dock, PotPlayer-style
menus/context menu, skins, hotkeys, frameless/mini/fullscreen modes."""
from __future__ import annotations

import base64
import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QFileDialog, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMenu, QMessageBox, QPushButton, QSlider, QStyle, QToolBar,
    QVBoxLayout, QWidget,
)

from .. import __version__
from ..core.bookmarks import Bookmarks
from ..core.config import Config, config_dir, default_screenshot_dir
from ..core.hotkeys import merge_hotkeys
from ..core.media import (
    AUDIO_EXTENSIONS, MEDIA_EXTENSIONS, PLAYLIST_EXTENSIONS,
    SUBTITLE_EXTENSIONS, VIDEO_EXTENSIONS, display_name, find_sidecar_subtitles,
    is_media, is_playlist, is_subtitle, is_url, scan_folder,
)
from ..core.playlist import Playlist, PlaylistItem, load_m3u, save_m3u
from ..core.themes import bundled_skins_dir, discover_skins, render_qss
from ..core.timefmt import clamp, format_time, parse_time
from .dialogs import (
    BookmarksDialog, EqualizerDialog, HotkeyEditorDialog,
    PreferencesDialog, VideoAdjustDialog,
)

SPEEDS = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0]
ASPECTS = ["auto", "16:9", "4:3", "21:9", "16:10", "1:1", "stretch"]


class SeekSlider(QSlider):
    """Click-to-jump slider (PotPlayer style) instead of page-stepping."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > 0:
            ratio = event.position().x() / max(1, self.width())
            self.setValue(int(self.minimum() + ratio * (self.maximum() - self.minimum())))
            self.sliderMoved.emit(self.value())
            event.accept()
            return
        super().mousePressEvent(event)


class TitleBar(QWidget):
    """Custom title bar used in frameless mode: drag to move, double-click
    to maximize, min/max/close buttons."""

    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self.setObjectName("titleBar")
        self._window = window
        self._drag_offset = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 2, 2, 2)
        self.title_label = QLabel("OmniPlayer")
        self.title_label.setObjectName("titleLabel")
        layout.addWidget(self.title_label, 1)
        for text, slot, name in (("—", window.showMinimized, "windowButton"),
                                 ("▢", self._toggle_max, "windowButton"),
                                 ("✕", window.close, "closeButton")):
            button = QPushButton(text)
            button.setObjectName(name)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(slot)
            layout.addWidget(button)

    def _toggle_max(self):
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = (event.globalPosition().toPoint()
                                 - self._window.frameGeometry().topLeft())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and not self._window.isMaximized():
            self._window.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        self._toggle_max()
        super().mouseDoubleClickEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, config: Config, engine, engine_error: str = "",
                 initial_files: list[str] | None = None):
        super().__init__()
        self.config = config
        self.engine = engine
        self.engine_error = engine_error
        self.skins = discover_skins(bundled_skins_dir(), config_dir() / "skins")
        self.playlist = Playlist(
            repeat_mode=config.get("playback.repeat_mode", "off"),
            shuffle=bool(config.get("playback.shuffle", False)))
        self.bookmarks = Bookmarks(config.data.setdefault("bookmarks", {}))
        self.current_path = ""
        self._ab_a: float | None = None
        self._ab_b: float | None = None
        self._pending_resume = 0.0
        self._last_resume_save = 0.0
        self._seeking = False
        self._mini = False
        self._pre_mini: dict = {}
        self._attached = False
        self._shortcuts: list[QShortcut] = []
        self._initial_files = initial_files or []

        self.setWindowTitle("OmniPlayer")
        self.setAcceptDrops(True)
        self._build_ui()
        self._build_menus()
        self._connect_engine()
        self.apply_appearance()
        self.apply_playback_settings()
        self._rebuild_hotkeys()
        self._restore_window()
        if engine_error:
            self._status(engine_error, 12000)
        else:
            self._status(f"Engine: {engine.display_name}", 5000)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.title_bar = TitleBar(self)
        self.title_bar.setVisible(False)
        layout.addWidget(self.title_bar)

        video = self.engine.widget()
        self._video_widget = video
        video.setMinimumSize(320, 180)
        video.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        video.customContextMenuRequested.connect(self._show_context_menu)
        video.installEventFilter(self)
        layout.addWidget(video, 1)

        transport = QWidget()
        t_layout = QVBoxLayout(transport)
        t_layout.setContentsMargins(8, 4, 8, 6)
        t_layout.setSpacing(2)
        seek_row = QHBoxLayout()
        self.time_label = QLabel("00:00")
        self.time_label.setObjectName("timeLabel")
        self.seek_slider = SeekSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek_slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.duration_label = QLabel("00:00")
        self.duration_label.setObjectName("timeLabel")
        seek_row.addWidget(self.time_label)
        seek_row.addWidget(self.seek_slider, 1)
        seek_row.addWidget(self.duration_label)
        t_layout.addLayout(seek_row)

        controls = QHBoxLayout()
        self.play_button = self._transport_button("▶", "Play/Pause (Space)",
                                                  self.toggle_play)
        self.prev_button = self._transport_button("⏮", "Previous", self.play_previous)
        self.next_button = self._transport_button("⏭", "Next", self.play_next)
        self.stop_button = self._transport_button("⏹", "Stop", self.stop)
        for button in (self.prev_button, self.play_button,
                       self.stop_button, self.next_button):
            controls.addWidget(button)
        self.ab_label = QLabel("")
        self.ab_label.setObjectName("muted")
        controls.addWidget(self.ab_label)
        controls.addStretch(1)
        self.mute_button = self._transport_button("🔊", "Mute (M)", self.toggle_mute)
        controls.addWidget(self.mute_button)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, self.engine.max_volume)
        self.volume_slider.setFixedWidth(110)
        self.volume_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        controls.addWidget(self.volume_slider)
        self.volume_label = QLabel("80%")
        self.volume_label.setObjectName("muted")
        controls.addWidget(self.volume_label)
        self.speed_combo = QComboBox()
        self.speed_combo.addItems([f"{s:g}×" for s in SPEEDS])
        self.speed_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.speed_combo.currentIndexChanged.connect(
            lambda i: self.set_speed(SPEEDS[i]))
        controls.addWidget(self.speed_combo)
        self.playlist_button = self._transport_button(
            "☰", "Playlist (P)", self.toggle_playlist)
        controls.addWidget(self.playlist_button)
        self.fullscreen_button = self._transport_button(
            "⛶", "Fullscreen (F)", self.toggle_fullscreen)
        controls.addWidget(self.fullscreen_button)
        t_layout.addLayout(controls)
        layout.addWidget(transport)
        self._transport = transport
        self.setCentralWidget(central)

        # Playlist dock
        dock = QDockWidget("Playlist", self)
        dock.setObjectName("playlistDock")
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        panel = QWidget()
        p_layout = QVBoxLayout(panel)
        p_layout.setContentsMargins(6, 6, 6, 6)
        self.playlist_list = QListWidget()
        self.playlist_list.itemDoubleClicked.connect(
            lambda item: self.play_index(self.playlist_list.row(item)))
        self.playlist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.playlist_list.customContextMenuRequested.connect(
            self._playlist_context_menu)
        self.playlist_list.installEventFilter(self)
        p_layout.addWidget(self.playlist_list, 1)
        row = QHBoxLayout()
        for text, tip, slot in (("＋ Files", "Add files", self.add_files_dialog),
                                ("＋ Folder", "Add folder", self.add_folder_dialog),
                                ("−", "Remove selected", self.remove_selected),
                                ("Clear", "Clear playlist", self.clear_playlist)):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(slot)
            row.addWidget(button)
        p_layout.addLayout(row)
        row2 = QHBoxLayout()
        self.shuffle_button = QPushButton("Shuffle")
        self.shuffle_button.setCheckable(True)
        self.shuffle_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shuffle_button.toggled.connect(self.set_shuffle)
        self.repeat_button = QPushButton("Repeat: Off")
        self.repeat_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.repeat_button.clicked.connect(self.cycle_repeat)
        save_btn = QPushButton("Save .m3u")
        save_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        save_btn.clicked.connect(self.save_playlist_dialog)
        load_btn = QPushButton("Load .m3u")
        load_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        load_btn.clicked.connect(self.load_playlist_dialog)
        for button in (self.shuffle_button, self.repeat_button, save_btn, load_btn):
            row2.addWidget(button)
        p_layout.addLayout(row2)
        dock.setWidget(panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.playlist_dock = dock
        dock.setVisible(bool(self.config.get("playlist.visible", True)))
        dock.visibilityChanged.connect(
            lambda visible: self.config.set("playlist.visible", bool(visible))
            if not self._mini and not self.isFullScreen() else None)
        self._sync_playlist_buttons()

        self.toolbar = QToolBar("Main toolbar", self)
        self.toolbar.setObjectName("mainToolbar")
        self.toolbar.setMovable(False)
        self.statusBar().showMessage("Ready")
        self._status_label = QLabel(self.engine.display_name)
        self.statusBar().addPermanentWidget(self._status_label)

    def _transport_button(self, text, tip, slot) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(slot)
        return button

    # --------------------------------------------------------------- menus
    def _action(self, text, slot, checkable=False, checked=False) -> QAction:
        action = QAction(text, self)
        action.setCheckable(checkable)
        action.setChecked(checked)
        action.triggered.connect(lambda _checked=False, s=slot: s())
        return action

    def _build_menus(self):
        bar = self.menuBar()

        open_menu = bar.addMenu("&Open")
        open_menu.addAction(self._action("Open File(s)…", self.open_files_dialog))
        open_menu.addAction(self._action("Open Folder…", self.open_folder_dialog))
        open_menu.addAction(self._action("Open URL…", self.open_url_dialog))
        self.recent_menu = open_menu.addMenu("Recent Files")
        self.recent_menu.aboutToShow.connect(self._rebuild_recent_menu)
        open_menu.addSeparator()
        open_menu.addAction(self._action("Preferences…", self.open_preferences))
        open_menu.addAction(self._action("Quit", self.close))

        playback = bar.addMenu("&Playback")
        playback.addAction(self._action("Play / Pause", self.toggle_play))
        playback.addAction(self._action("Stop", self.stop))
        playback.addAction(self._action("Next", self.play_next))
        playback.addAction(self._action("Previous", self.play_previous))
        playback.addSeparator()
        playback.addAction(self._action("Go to Time…", self.go_to_time))
        playback.addAction(self._action("A-B Repeat (set A / B / clear)", self.ab_repeat))
        playback.addAction(self._action("Add Bookmark", self.add_bookmark))
        playback.addAction(self._action("Bookmarks…", self.show_bookmarks))
        speed_menu = playback.addMenu("Playback Speed")
        for speed in SPEEDS:
            speed_menu.addAction(self._action(
                f"{speed:g}×", lambda s=speed: self.set_speed(s)))
        playback.addSeparator()
        self.shuffle_action = self._action("Shuffle", lambda: self.set_shuffle(
            not self.playlist.shuffle), checkable=True,
            checked=self.playlist.shuffle)
        playback.addAction(self.shuffle_action)
        repeat_menu = playback.addMenu("Repeat")
        group = QActionGroup(self)
        self._repeat_actions = {}
        for mode, label in (("off", "Off"), ("all", "Repeat All"), ("one", "Repeat One")):
            action = self._action(label, lambda m=mode: self.set_repeat(m),
                                  checkable=True,
                                  checked=self.playlist.repeat_mode == mode)
            group.addAction(action)
            repeat_menu.addAction(action)
            self._repeat_actions[mode] = action

        video_menu = bar.addMenu("&Video")
        video_menu.addAction(self._action("Fullscreen", self.toggle_fullscreen))
        video_menu.addAction(self._action("Mini Mode", self.toggle_mini_mode))
        self.on_top_action = self._action(
            "Always on Top", self.toggle_always_on_top, checkable=True,
            checked=bool(self.config.get("general.always_on_top", False)))
        video_menu.addAction(self.on_top_action)
        aspect_menu = video_menu.addMenu("Aspect Ratio")
        for ratio in ASPECTS:
            aspect_menu.addAction(self._action(
                ratio, lambda r=ratio: self.set_aspect(r)))
        video_menu.addAction(self._action("Video Adjustment…", self.open_video_adjust))
        self.deinterlace_action = self._action(
            "Deinterlace (libmpv)", self.toggle_deinterlace, checkable=True,
            checked=bool(self.config.get("video.deinterlace", False)))
        video_menu.addAction(self.deinterlace_action)
        video_menu.addAction(self._action("Capture Frame", self.screenshot))
        self.chapters_menu = video_menu.addMenu("Chapters")
        self.chapters_menu.aboutToShow.connect(self._rebuild_chapters_menu)

        audio_menu = bar.addMenu("&Audio")
        self.audio_tracks_menu = audio_menu.addMenu("Audio Track")
        self.audio_tracks_menu.aboutToShow.connect(
            lambda: self._rebuild_tracks_menu(self.audio_tracks_menu, "audio"))
        audio_menu.addAction(self._action("Equalizer…", self.open_equalizer))
        audio_menu.addAction(self._action("Mute", self.toggle_mute))
        audio_menu.addAction(self._action(
            "Audio Delay −0.1s", lambda: self.adjust_audio_delay(-0.1)))
        audio_menu.addAction(self._action(
            "Audio Delay +0.1s", lambda: self.adjust_audio_delay(0.1)))

        subs_menu = bar.addMenu("&Subtitles")
        subs_menu.addAction(self._action("Load Subtitle File…", self.load_subtitle_dialog))
        self.sub_tracks_menu = subs_menu.addMenu("Subtitle Track")
        self.sub_tracks_menu.aboutToShow.connect(
            lambda: self._rebuild_tracks_menu(self.sub_tracks_menu, "subtitle"))
        self.subs_enabled_action = self._action(
            "Show Subtitles", self.toggle_subtitles, checkable=True,
            checked=bool(self.config.get("subtitles.enabled", True)))
        subs_menu.addAction(self.subs_enabled_action)
        subs_menu.addAction(self._action(
            "Delay −0.1s", lambda: self.adjust_subtitle_delay(-0.1)))
        subs_menu.addAction(self._action(
            "Delay +0.1s", lambda: self.adjust_subtitle_delay(0.1)))
        subs_menu.addAction(self._action(
            "Subtitle Settings…", lambda: self.open_preferences("Subtitles")))

        playlist_menu = bar.addMenu("Play&list")
        playlist_menu.addAction(self._action("Show / Hide Playlist", self.toggle_playlist))
        playlist_menu.addAction(self._action("Add Files…", self.add_files_dialog))
        playlist_menu.addAction(self._action("Add Folder…", self.add_folder_dialog))
        playlist_menu.addAction(self._action("Remove Selected", self.remove_selected))
        playlist_menu.addAction(self._action("Clear Playlist", self.clear_playlist))
        playlist_menu.addSeparator()
        playlist_menu.addAction(self._action("Save Playlist (.m3u)…",
                                             self.save_playlist_dialog))
        playlist_menu.addAction(self._action("Load Playlist (.m3u)…",
                                             self.load_playlist_dialog))

        tools = bar.addMenu("&Tools")
        tools.addAction(self._action("Preferences…", self.open_preferences))
        tools.addAction(self._action("Hotkeys…", self.open_hotkeys))
        skin_menu = tools.addMenu("Skin")
        for skin_id, skin in self.skins.items():
            skin_menu.addAction(self._action(
                skin["name"], lambda s=skin_id: self.set_skin(s)))
        tools.addAction(self._action(
            "Frameless Window", self.toggle_frameless, checkable=True,
            checked=bool(self.config.get("general.frameless", False))))
        self.frameless_action = tools.actions()[-1]
        tools.addAction(self._action("Capture Frame", self.screenshot))
        tools.addAction(self._action("Open Screenshot Folder",
                                     self.open_screenshot_folder))

        help_menu = bar.addMenu("&Help")
        help_menu.addAction(self._action("About OmniPlayer", self.show_about))
        help_menu.addAction(self._action("Keyboard Shortcuts…", self.open_hotkeys))

    def _rebuild_recent_menu(self):
        self.recent_menu.clear()
        recent = self.config.data.get("recent_files", [])
        if not recent:
            action = self.recent_menu.addAction("(empty)")
            action.setEnabled(False)
            return
        for path in recent:
            self.recent_menu.addAction(self._action(
                display_name(path), lambda p=path: self.open_paths([p])))
        self.recent_menu.addSeparator()
        self.recent_menu.addAction(self._action(
            "Clear Recent", lambda: (self.config.clear_recent(), self.config.save())))

    def _rebuild_tracks_menu(self, menu: QMenu, kind: str):
        menu.clear()
        tracks = [t for t in self.engine.tracks() if t.kind == kind]
        if kind == "subtitle" and hasattr(self.engine, "disable_subtitles"):
            menu.addAction(self._action("Off", self.engine.disable_subtitles))
        if not tracks:
            action = menu.addAction("(none — needs libmpv engine or loaded media)")
            action.setEnabled(False)
            return
        for track in tracks:
            label = ("✓ " if track.selected else "   ") + track.title
            menu.addAction(self._action(
                label, lambda t=track: self._select_track(t)))

    def _rebuild_chapters_menu(self):
        self.chapters_menu.clear()
        chapters = self.engine.chapters()
        if not chapters:
            action = self.chapters_menu.addAction(
                "(none — needs libmpv engine or chaptered media)")
            action.setEnabled(False)
            return
        for chapter in chapters:
            self.chapters_menu.addAction(self._action(
                f"{format_time(chapter.time)}  {chapter.title}",
                lambda i=chapter.index: self.engine.seek_chapter(i)))

    def _select_track(self, track):
        if self.engine.select_track(track):
            self._status(f"{track.kind.capitalize()} track: {track.title}")
        else:
            self._status("Could not switch track with this engine.")

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        menu.addAction(self._action("Play / Pause", self.toggle_play))
        menu.addAction(self._action("Stop", self.stop))
        menu.addAction(self._action("Next", self.play_next))
        menu.addAction(self._action("Previous", self.play_previous))
        menu.addSeparator()
        menu.addAction(self._action("Open File(s)…", self.open_files_dialog))
        menu.addAction(self._action("Open URL…", self.open_url_dialog))
        menu.addSeparator()
        menu.addAction(self._action("Fullscreen", self.toggle_fullscreen))
        menu.addAction(self._action("Mini Mode", self.toggle_mini_mode))
        menu.addAction(self._action("Always on Top", self.toggle_always_on_top))
        menu.addAction(self._action("Capture Frame", self.screenshot))
        menu.addSeparator()
        menu.addAction(self._action("A-B Repeat", self.ab_repeat))
        menu.addAction(self._action("Add Bookmark", self.add_bookmark))
        menu.addAction(self._action("Bookmarks…", self.show_bookmarks))
        menu.addSeparator()
        menu.addAction(self._action("Video Adjustment…", self.open_video_adjust))
        menu.addAction(self._action("Equalizer…", self.open_equalizer))
        menu.addAction(self._action("Load Subtitle…", self.load_subtitle_dialog))
        menu.addSeparator()
        menu.addAction(self._action("Preferences…", self.open_preferences))
        menu.exec(self._video_widget.mapToGlobal(pos))

    def _playlist_context_menu(self, pos):
        item = self.playlist_list.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            row = self.playlist_list.row(item)
            menu.addAction(self._action("Play", lambda: self.play_index(row)))
            menu.addAction(self._action("Remove", lambda: self._remove_index(row)))
            menu.addSeparator()
        menu.addAction(self._action("Add Files…", self.add_files_dialog))
        menu.addAction(self._action("Add Folder…", self.add_folder_dialog))
        menu.addAction(self._action("Clear Playlist", self.clear_playlist))
        menu.exec(self.playlist_list.mapToGlobal(pos))

    # ------------------------------------------------------------- hotkeys
    def _hotkey_handlers(self) -> dict:
        cfg = self.config
        return {
            "play_pause": self.toggle_play,
            "stop": self.stop,
            "seek_forward": lambda: self.seek_relative(
                float(cfg.get("playback.seek_step", 5))),
            "seek_backward": lambda: self.seek_relative(
                -float(cfg.get("playback.seek_step", 5))),
            "seek_forward_big": lambda: self.seek_relative(
                float(cfg.get("playback.seek_step_big", 30))),
            "seek_backward_big": lambda: self.seek_relative(
                -float(cfg.get("playback.seek_step_big", 30))),
            "volume_up": lambda: self.adjust_volume(
                int(cfg.get("playback.volume_step", 5))),
            "volume_down": lambda: self.adjust_volume(
                -int(cfg.get("playback.volume_step", 5))),
            "mute": self.toggle_mute,
            "fullscreen": self.toggle_fullscreen,
            "exit_fullscreen": self.exit_fullscreen_or_mini,
            "next": self.play_next,
            "previous": self.play_previous,
            "open_file": self.open_files_dialog,
            "open_folder": self.open_folder_dialog,
            "open_url": self.open_url_dialog,
            "playlist_toggle": self.toggle_playlist,
            "mini_mode": self.toggle_mini_mode,
            "always_on_top": self.toggle_always_on_top,
            "screenshot": self.screenshot,
            "speed_up": lambda: self.step_speed(1),
            "speed_down": lambda: self.step_speed(-1),
            "speed_reset": lambda: self.set_speed(1.0),
            "ab_repeat": self.ab_repeat,
            "bookmark_add": self.add_bookmark,
            "bookmark_list": self.show_bookmarks,
            "subtitle_delay_minus": lambda: self.adjust_subtitle_delay(-0.1),
            "subtitle_delay_plus": lambda: self.adjust_subtitle_delay(0.1),
            "audio_delay_minus": lambda: self.adjust_audio_delay(-0.1),
            "audio_delay_plus": lambda: self.adjust_audio_delay(0.1),
            "preferences": self.open_preferences,
            "quit": self.close,
        }

    def _rebuild_hotkeys(self):
        for shortcut in self._shortcuts:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts = []
        bindings = merge_hotkeys(self.config.data.get("hotkeys"))
        handlers = self._hotkey_handlers()
        for action, key in bindings.items():
            if not key or action not in handlers:
                continue
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(handlers[action])
            self._shortcuts.append(shortcut)

    # -------------------------------------------------------------- engine
    def _connect_engine(self):
        self.engine.on_position = self._on_position
        self.engine.on_duration = self._on_duration
        self.engine.on_state = self._on_state
        self.engine.on_end = self._on_end
        self.engine.on_error = lambda msg: self._status(f"⚠ {msg}", 10000)

    def _on_position(self, seconds: float):
        if not self._seeking:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int(seconds))
            self.seek_slider.blockSignals(False)
        self.time_label.setText(format_time(seconds))
        if (self._ab_a is not None and self._ab_b is not None
                and seconds >= self._ab_b):
            self.engine.seek(self._ab_a)
        if (self.current_path and self.engine.is_playing
                and abs(seconds - self._last_resume_save) >= 5):
            self._last_resume_save = seconds
            self.config.set_resume(self.current_path, seconds, self.engine.duration)

    def _on_duration(self, seconds: float):
        self.seek_slider.setRange(0, int(seconds))
        self.duration_label.setText(format_time(seconds))
        item = self.playlist.current
        if item is not None and seconds:
            item.duration = seconds
            self._refresh_playlist()
        if self._pending_resume and seconds:
            target = self._pending_resume
            self._pending_resume = 0.0
            if 5 < target < seconds - 10:
                self.engine.seek(target)
                self._status(f"Resumed at {format_time(target)}")

    def _on_state(self, state: str):
        self.play_button.setText("⏸" if state == "playing" else "▶")
        if state == "buffering":
            self._status("Buffering…", 3000)

    def _on_end(self):
        if self.current_path:
            self.config.set_resume(self.current_path, self.engine.duration,
                                   self.engine.duration)
        if not self.config.get("playback.autoplay_next", True) \
                and self.playlist.repeat_mode == "off":
            return
        nxt = self.playlist.next_index(auto=True)
        if nxt >= 0:
            if nxt == self.playlist.current_index:
                self.engine.seek(0)
                self.engine.play()
            else:
                self.play_index(nxt)

    # ------------------------------------------------------------ playback
    def toggle_play(self):
        if not self.current_path:
            if len(self.playlist):
                self.play_index(max(0, self.playlist.current_index))
            else:
                self.open_files_dialog()
            return
        self.engine.toggle_pause()

    def stop(self):
        self._save_resume()
        self.engine.stop()
        self.play_button.setText("▶")

    def seek_relative(self, delta: float):
        self.engine.seek_relative(delta)

    def _on_seek_moved(self, value: int):
        self.time_label.setText(format_time(value))

    def _on_seek_released(self):
        self._seeking = False
        self.engine.seek(float(self.seek_slider.value()))

    def _on_volume_changed(self, value: int):
        self.engine.set_volume(value)
        self.volume_label.setText(f"{value}%")
        self.config.set("playback.volume", value)
        if value > 0 and self.config.get("playback.muted", False):
            self.config.set("playback.muted", False)
            self.engine.set_muted(False)
            self.mute_button.setText("🔊")

    def adjust_volume(self, delta: int):
        self.volume_slider.setValue(
            int(clamp(self.volume_slider.value() + delta, 0, self.engine.max_volume)))

    def toggle_mute(self):
        muted = not bool(self.config.get("playback.muted", False))
        self.config.set("playback.muted", muted)
        self.engine.set_muted(muted)
        self.mute_button.setText("🔇" if muted else "🔊")

    def set_speed(self, speed: float):
        speed = float(clamp(speed, 0.1, 4.0))
        self.engine.set_speed(speed)
        self.config.set("playback.speed", speed)
        if speed in SPEEDS:
            self.speed_combo.blockSignals(True)
            self.speed_combo.setCurrentIndex(SPEEDS.index(speed))
            self.speed_combo.blockSignals(False)
        self._status(f"Speed {speed:g}×", 2000)

    def step_speed(self, direction: int):
        current = float(self.config.get("playback.speed", 1.0))
        index = min(range(len(SPEEDS)), key=lambda i: abs(SPEEDS[i] - current))
        index = int(clamp(index + direction, 0, len(SPEEDS) - 1))
        self.set_speed(SPEEDS[index])

    def play_next(self):
        nxt = self.playlist.next_index(auto=False)
        if nxt >= 0:
            self.play_index(nxt)
        else:
            self._status("End of playlist", 2000)

    def play_previous(self):
        # PotPlayer behaviour: restart current if well into it.
        if self.engine.position > 3:
            self.engine.seek(0)
            return
        prev = self.playlist.previous_index()
        if prev >= 0:
            self.play_index(prev)

    def play_index(self, index: int):
        item = self.playlist.set_current(index)
        if item is None:
            return
        self._save_resume()
        self.current_path = item.path
        self._ab_a = self._ab_b = None
        self._update_ab_label()
        self._last_resume_save = 0.0
        self._pending_resume = (
            self.config.get_resume(item.path)
            if self.config.get("general.resume_playback", True) else 0.0)
        self.engine.load(item.path, autoplay=True)
        self.apply_playback_settings()
        self.config.add_recent(item.path)
        self.config.save()
        self.setWindowTitle(f"{item.title} — OmniPlayer")
        self.title_bar.title_label.setText(f"{item.title} — OmniPlayer")
        self._refresh_playlist()
        self._status(f"Playing: {item.title}", 4000)
        if self.config.get("subtitles.auto_load_sidecar", True):
            sidecars = find_sidecar_subtitles(item.path)
            if sidecars and self.engine.supports_external_subtitles:
                QTimer.singleShot(600, lambda p=sidecars[0]: self._load_subtitle(p))

    def _save_resume(self):
        if self.current_path and self.engine.position:
            self.config.set_resume(self.current_path, self.engine.position,
                                   self.engine.duration)

    def go_to_time(self):
        text, ok = QInputDialog.getText(
            self, "Go to Time", "Time (e.g. 1:23 or 90):")
        if not ok or not text.strip():
            return
        try:
            self.engine.seek(parse_time(text))
        except ValueError:
            QMessageBox.warning(self, "Go to Time", f"Invalid time: {text!r}")

    def ab_repeat(self):
        position = self.engine.position
        if self._ab_a is None:
            self._ab_a = position
            self._status(f"A-B repeat: A = {format_time(position)} — press again for B")
        elif self._ab_b is None:
            if position <= self._ab_a:
                self._status("B must be after A", 3000)
                return
            self._ab_b = position
            self._status(f"A-B repeat: {format_time(self._ab_a)} → {format_time(position)}")
        else:
            self._ab_a = self._ab_b = None
            self._status("A-B repeat cleared", 2000)
        self._update_ab_label()

    def _update_ab_label(self):
        if self._ab_a is not None and self._ab_b is not None:
            self.ab_label.setText(f"A–B {format_time(self._ab_a)}–{format_time(self._ab_b)}")
        elif self._ab_a is not None:
            self.ab_label.setText(f"A {format_time(self._ab_a)}…")
        else:
            self.ab_label.setText("")

    # -------------------------------------------------------------- opening
    def _media_filter(self) -> str:
        media = " ".join(f"*{e}" for e in sorted(MEDIA_EXTENSIONS))
        video = " ".join(f"*{e}" for e in sorted(VIDEO_EXTENSIONS))
        audio = " ".join(f"*{e}" for e in sorted(AUDIO_EXTENSIONS))
        subs = " ".join(f"*{e}" for e in sorted(SUBTITLE_EXTENSIONS))
        playlists = " ".join(f"*{e}" for e in sorted(PLAYLIST_EXTENSIONS))
        return (f"Media files ({media});;Video ({video});;Audio ({audio});;"
                f"Playlists ({playlists});;Subtitles ({subs});;All files (*)")

    def open_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Open File(s)", "", self._media_filter())
        if files:
            self.open_paths(files)

    def add_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add File(s) to Playlist", "", self._media_filter())
        if files:
            self.open_paths(files, play=False)

    def open_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Open Folder")
        if folder:
            self.open_paths([folder])

    def add_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Add Folder to Playlist")
        if folder:
            self.open_paths([folder], play=False)

    def open_url_dialog(self):
        url, ok = QInputDialog.getText(self, "Open URL", "Stream / file URL:")
        if ok and url.strip():
            self.open_paths([url.strip()])

    def open_paths(self, paths: list[str], play: bool = True):
        """Add media/folders/playlists/subtitles; play the first new item."""
        media_paths: list[str] = []
        for path in paths:
            if is_url(path):
                media_paths.append(path)
            elif os.path.isdir(path):
                media_paths.extend(scan_folder(
                    path, recursive=bool(
                        self.config.get("playlist.recursive_folder_scan", False))))
            elif is_playlist(path):
                try:
                    media_paths.extend(item.path for item in load_m3u(path))
                except OSError as exc:
                    self._status(f"⚠ Could not read playlist: {exc}", 6000)
            elif is_subtitle(path):
                self._load_subtitle(path)
            elif is_media(path) or os.path.isfile(path):
                media_paths.append(path)
        if not media_paths:
            if paths:
                self._status("No playable media found.", 4000)
            return
        if play and self.config.get("playlist.clear_on_open", False):
            self.playlist.clear()
        first_new = len(self.playlist)
        self.playlist.add(media_paths)
        self._refresh_playlist()
        if play:
            self.play_index(first_new)
        else:
            self._status(f"Added {len(media_paths)} item(s) to playlist", 3000)

    # ------------------------------------------------------------- playlist
    def _refresh_playlist(self):
        self.playlist_list.blockSignals(True)
        self.playlist_list.clear()
        for index, item in enumerate(self.playlist.items):
            prefix = "▶ " if index == self.playlist.current_index else "   "
            suffix = f"   [{format_time(item.duration)}]" if item.duration else ""
            widget_item = QListWidgetItem(f"{prefix}{index + 1}. {item.title}{suffix}")
            widget_item.setToolTip(item.path)
            self.playlist_list.addItem(widget_item)
        if self.playlist.current_index >= 0:
            self.playlist_list.setCurrentRow(self.playlist.current_index)
        self.playlist_list.blockSignals(False)

    def _remove_index(self, index: int):
        was_current = index == self.playlist.current_index
        self.playlist.remove(index)
        self._refresh_playlist()
        if was_current:
            self.stop()
            self.current_path = ""

    def remove_selected(self):
        row = self.playlist_list.currentRow()
        if row >= 0:
            self._remove_index(row)

    def clear_playlist(self):
        self.playlist.clear()
        self._refresh_playlist()
        self.stop()
        self.current_path = ""
        self.setWindowTitle("OmniPlayer")

    def toggle_playlist(self):
        self.playlist_dock.setVisible(not self.playlist_dock.isVisible())

    def set_shuffle(self, enabled: bool):
        self.playlist.shuffle = bool(enabled)
        self.config.set("playback.shuffle", bool(enabled))
        self._sync_playlist_buttons()

    def set_repeat(self, mode: str):
        self.playlist.set_repeat_mode(mode)
        self.config.set("playback.repeat_mode", self.playlist.repeat_mode)
        self._sync_playlist_buttons()

    def cycle_repeat(self):
        self.set_repeat(self.playlist.cycle_repeat())

    def _sync_playlist_buttons(self):
        self.shuffle_button.blockSignals(True)
        self.shuffle_button.setChecked(self.playlist.shuffle)
        self.shuffle_button.blockSignals(False)
        if hasattr(self, "shuffle_action"):
            self.shuffle_action.blockSignals(True)
            self.shuffle_action.setChecked(self.playlist.shuffle)
            self.shuffle_action.blockSignals(False)
        labels = {"off": "Repeat: Off", "all": "Repeat: All", "one": "Repeat: One"}
        self.repeat_button.setText(labels[self.playlist.repeat_mode])
        if hasattr(self, "_repeat_actions"):
            for mode, action in self._repeat_actions.items():
                action.blockSignals(True)
                action.setChecked(mode == self.playlist.repeat_mode)
                action.blockSignals(False)

    def save_playlist_dialog(self):
        if not len(self.playlist):
            self._status("Playlist is empty", 3000)
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Playlist", "playlist.m3u8",
            "M3U playlist (*.m3u *.m3u8)")
        if path:
            try:
                save_m3u(self.playlist.items, path)
                self._status(f"Playlist saved: {path}")
            except OSError as exc:
                QMessageBox.warning(self, "Save Playlist", str(exc))

    def load_playlist_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Playlist", "", "M3U playlist (*.m3u *.m3u8)")
        if path:
            self.open_paths([path])

    # ------------------------------------------------- video/audio/subtitles
    def screenshot(self):
        folder = Path(self.config.get("general.screenshot_dir", "")
                      or default_screenshot_dir())
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Capture Frame", str(exc))
            return
        fmt = self.config.get("general.screenshot_format", "png")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        stem = Path(display_name(self.current_path)).stem if self.current_path else "frame"
        path = folder / f"{stem}_{stamp}_{format_time(self.engine.position).replace(':', '-')}.{fmt}"
        if self.engine.screenshot(str(path)):
            self._status(f"Frame saved: {path}", 6000)
            return
        # Last resort: grab the widget (may be black with native rendering).
        pixmap = self._video_widget.grab()
        if not pixmap.isNull() and pixmap.save(str(path)):
            self._status(f"Frame saved (window grab): {path}", 6000)
        else:
            self._status("⚠ Frame capture failed — load media first "
                         "(libmpv engine gives exact frames).", 6000)

    def open_screenshot_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        folder = Path(self.config.get("general.screenshot_dir", "")
                      or default_screenshot_dir())
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def set_aspect(self, ratio: str):
        self.config.set("video.aspect_ratio", ratio)
        if self.engine.set_aspect_ratio(ratio):
            self._status(f"Aspect ratio: {ratio}", 2500)
        else:
            self._status(f"⚠ Aspect '{ratio}' needs the libmpv engine "
                         "(stored for when it is active).", 5000)

    def toggle_deinterlace(self):
        enabled = not bool(self.config.get("video.deinterlace", False))
        self.config.set("video.deinterlace", enabled)
        self.deinterlace_action.setChecked(enabled)
        if not self.engine.set_deinterlace(enabled):
            self._status("⚠ Deinterlace needs the libmpv engine (stored).", 4000)

    def open_video_adjust(self):
        values = {key: self.config.get(f"video.{key}", 0)
                  for key in ("brightness", "contrast", "saturation",
                              "hue", "gamma", "sharpness")}
        dialog = VideoAdjustDialog(
            values, self.engine.supports_video_adjust,
            self._apply_video_adjust, parent=self)
        dialog.exec()

    def _apply_video_adjust(self, values: dict):
        for key, value in values.items():
            self.config.set(f"video.{key}", value)
        self.engine.set_video_adjust(values)

    def open_equalizer(self):
        dialog = EqualizerDialog(
            self.config.get("audio.equalizer_bands", [0.0] * 10),
            bool(self.config.get("audio.equalizer_enabled", False)),
            bool(self.config.get("audio.normalize", False)),
            self.config.get("audio.equalizer_preset", "Flat"),
            self.engine.supports_equalizer, self._apply_equalizer, parent=self)
        dialog.exec()

    def _apply_equalizer(self, bands, enabled, normalize, preset):
        self.config.set("audio.equalizer_bands", bands)
        self.config.set("audio.equalizer_enabled", enabled)
        self.config.set("audio.normalize", normalize)
        self.config.set("audio.equalizer_preset", preset)
        self.engine.set_equalizer(bands, enabled, normalize)

    def load_subtitle_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Subtitle", "",
            "Subtitles (*.srt *.ass *.ssa *.vtt *.sub *.smi);;All files (*)")
        if path:
            self._load_subtitle(path)

    def _load_subtitle(self, path: str):
        if self.engine.load_subtitle(path):
            self._status(f"Subtitle loaded: {display_name(path)}")
        else:
            self._status("⚠ External subtitles need the libmpv engine. "
                         "See README to install libmpv.", 6000)

    def adjust_subtitle_delay(self, delta: float):
        delay = round(float(self.config.get("subtitles.delay", 0.0)) + delta, 2)
        self.config.set("subtitles.delay", delay)
        if self.engine.set_subtitle_delay(delay):
            self._status(f"Subtitle delay {delay:+.1f}s", 2500)
        else:
            self._status(f"Subtitle delay {delay:+.1f}s (stored; libmpv applies it)",
                         3500)

    def adjust_audio_delay(self, delta: float):
        delay = round(float(self.config.get("audio.audio_delay", 0.0)) + delta, 2)
        self.config.set("audio.audio_delay", delay)
        if self.engine.set_audio_delay(delay):
            self._status(f"Audio delay {delay:+.1f}s", 2500)
        else:
            self._status(f"Audio delay {delay:+.1f}s (stored; libmpv applies it)",
                         3500)

    def toggle_subtitles(self):
        enabled = not bool(self.config.get("subtitles.enabled", True))
        self.config.set("subtitles.enabled", enabled)
        self.subs_enabled_action.setChecked(enabled)
        self._apply_subtitle_style()

    def _apply_subtitle_style(self):
        self.engine.set_subtitle_style(
            int(self.config.get("subtitles.font_size", 42)),
            str(self.config.get("subtitles.color", "#FFFFFF")),
            int(self.config.get("subtitles.position", 100)),
            bool(self.config.get("subtitles.enabled", True)))
        self.engine.set_subtitle_delay(
            float(self.config.get("subtitles.delay", 0.0)))

    # ------------------------------------------------------------- bookmarks
    def add_bookmark(self):
        if not self.current_path:
            self._status("Load media first", 2500)
            return
        entry = self.bookmarks.add(self.current_path, self.engine.position)
        self.config.save()
        self._status(f"Bookmark added at {format_time(entry['time'])}", 3000)

    def show_bookmarks(self):
        entries = self.bookmarks.list(self.current_path) if self.current_path else []
        dialog = BookmarksDialog(
            display_name(self.current_path) if self.current_path else "",
            entries,
            on_jump=lambda s: self.engine.seek(s),
            on_delete=lambda s: (self.bookmarks.delete(self.current_path, s),
                                 self.config.save()),
            on_clear=lambda: (self.bookmarks.clear(self.current_path),
                              self.config.save()),
            parent=self)
        dialog.exec()

    # ------------------------------------------------------- window / modes
    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self._pre_fullscreen_playlist = self.playlist_dock.isVisible()
            self.playlist_dock.hide()
            self.showFullScreen()

    def exit_fullscreen_or_mini(self):
        if self.isFullScreen():
            self.showNormal()
            self.playlist_dock.setVisible(
                getattr(self, "_pre_fullscreen_playlist", True))
        elif self._mini:
            self.toggle_mini_mode()

    def toggle_mini_mode(self):
        if not self._mini:
            self._pre_mini = {
                "size": self.size(),
                "playlist": self.playlist_dock.isVisible(),
                "menubar": self.menuBar().isVisible(),
                "toolbar": self.toolbar.isVisible(),
            }
            self._mini = True
            self.playlist_dock.hide()
            self.menuBar().hide()
            self.toolbar.hide()
            self.statusBar().hide()
            self.resize(520, 360)
            self._status("Mini mode — Esc or Ctrl+M to exit", 3000)
        else:
            self._mini = False
            self.menuBar().setVisible(self._pre_mini.get("menubar", True))
            self.apply_appearance()  # restores toolbar/statusbar per config
            self.playlist_dock.setVisible(self._pre_mini.get("playlist", True))
            size = self._pre_mini.get("size")
            if size:
                self.resize(size)

    def toggle_always_on_top(self):
        enabled = not bool(self.config.get("general.always_on_top", False))
        self.config.set("general.always_on_top", enabled)
        self.on_top_action.setChecked(enabled)
        self._apply_window_flags()
        self._status(f"Always on top: {'on' if enabled else 'off'}", 2500)

    def toggle_frameless(self):
        enabled = not bool(self.config.get("general.frameless", False))
        self.config.set("general.frameless", enabled)
        self.frameless_action.setChecked(enabled)
        self._apply_window_flags()

    def _apply_window_flags(self):
        geometry = self.saveGeometry()
        was_visible = self.isVisible()
        flags = Qt.WindowType.Window
        if self.config.get("general.frameless", False):
            flags |= Qt.WindowType.FramelessWindowHint
        if self.config.get("general.always_on_top", False):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.title_bar.setVisible(bool(self.config.get("general.frameless", False)))
        if was_visible:
            self.show()
            self.restoreGeometry(geometry)

    # ---------------------------------------------------------- appearance
    def set_skin(self, skin_id: str):
        self.config.set("appearance.skin", skin_id)
        self.apply_appearance()
        self.config.save()
        self._status(f"Skin: {self.skins.get(skin_id, {}).get('name', skin_id)}", 2500)

    def apply_appearance(self):
        skin_id = self.config.get("appearance.skin", "midnight")
        skin = self.skins.get(skin_id) or next(iter(self.skins.values()))
        qss = render_qss(
            skin,
            accent_override=str(self.config.get("appearance.accent_color", "")),
            font_size=int(self.config.get("appearance.font_size", 13)))
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss)
        opacity = float(clamp(float(self.config.get("appearance.opacity", 1.0)),
                              0.5, 1.0))
        self.setWindowOpacity(opacity)
        self._rebuild_toolbar()
        if not self._mini:
            self.statusBar().setVisible(
                bool(self.config.get("appearance.show_statusbar", True)))

    def _rebuild_toolbar(self):
        self.toolbar.clear()
        items = self.config.get("appearance.toolbar_items", {}) or {}
        style = self.style()
        definitions = [
            ("open", style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton),
             "Open", self.open_files_dialog),
            ("play", style.standardIcon(QStyle.StandardPixmap.SP_MediaPlay),
             "Play/Pause", self.toggle_play),
            ("stop", style.standardIcon(QStyle.StandardPixmap.SP_MediaStop),
             "Stop", self.stop),
            ("prev", style.standardIcon(QStyle.StandardPixmap.SP_MediaSkipBackward),
             "Previous", self.play_previous),
            ("next", style.standardIcon(QStyle.StandardPixmap.SP_MediaSkipForward),
             "Next", self.play_next),
            ("playlist", style.standardIcon(QStyle.StandardPixmap.SP_FileDialogListView),
             "Playlist", self.toggle_playlist),
            ("fullscreen", style.standardIcon(QStyle.StandardPixmap.SP_TitleBarMaxButton),
             "Fullscreen", self.toggle_fullscreen),
            ("screenshot", style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton),
             "Capture frame", self.screenshot),
            ("preferences", style.standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView),
             "Preferences", self.open_preferences),
        ]
        for key, icon, text, slot in definitions:
            if items.get(key, True):
                action = QAction(icon, text, self)
                action.triggered.connect(lambda _c=False, s=slot: s())
                self.toolbar.addAction(action)
        position = self.config.get("appearance.toolbar_position", "top")
        area = (Qt.ToolBarArea.BottomToolBarArea if position == "bottom"
                else Qt.ToolBarArea.TopToolBarArea)
        self.removeToolBar(self.toolbar)
        self.addToolBar(area, self.toolbar)
        self.toolbar.setVisible(
            bool(self.config.get("appearance.show_toolbar", True)) and not self._mini)

    def apply_playback_settings(self):
        volume = int(self.config.get("playback.volume", 80))
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(int(clamp(volume, 0, self.engine.max_volume)))
        self.volume_slider.blockSignals(False)
        self.volume_label.setText(f"{self.volume_slider.value()}%")
        self.engine.set_volume(self.volume_slider.value())
        muted = bool(self.config.get("playback.muted", False))
        self.engine.set_muted(muted)
        self.mute_button.setText("🔇" if muted else "🔊")
        speed = float(self.config.get("playback.speed", 1.0))
        self.engine.set_speed(speed)
        if speed in SPEEDS:
            self.speed_combo.blockSignals(True)
            self.speed_combo.setCurrentIndex(SPEEDS.index(speed))
            self.speed_combo.blockSignals(False)
        self.engine.set_aspect_ratio(str(self.config.get("video.aspect_ratio", "auto")))
        self.engine.set_deinterlace(bool(self.config.get("video.deinterlace", False)))
        self._apply_video_adjust({key: self.config.get(f"video.{key}", 0)
                                  for key in ("brightness", "contrast",
                                              "saturation", "hue", "gamma",
                                              "sharpness")})
        self.engine.set_equalizer(
            self.config.get("audio.equalizer_bands", [0.0] * 10),
            bool(self.config.get("audio.equalizer_enabled", False)),
            bool(self.config.get("audio.normalize", False)))
        self.engine.set_audio_delay(float(self.config.get("audio.audio_delay", 0.0)))
        self._apply_subtitle_style()

    # ------------------------------------------------------------ dialogs
    def open_preferences(self, page: str = ""):
        dialog = PreferencesDialog(
            self.config, self.skins, self.engine.display_name,
            open_hotkeys=self.open_hotkeys,
            open_video_adjust=self.open_video_adjust,
            open_equalizer=self.open_equalizer, parent=self)
        if page:
            for i in range(dialog.tabs.count()):
                if dialog.tabs.tabText(i) == page:
                    dialog.tabs.setCurrentIndex(i)
                    break
        if dialog.exec():
            self.playlist.set_repeat_mode(
                self.config.get("playback.repeat_mode", "off"))
            self.playlist.shuffle = bool(self.config.get("playback.shuffle", False))
            self._sync_playlist_buttons()
            self.playlist_dock.setVisible(
                bool(self.config.get("playlist.visible", True)))
            self.on_top_action.setChecked(
                bool(self.config.get("general.always_on_top", False)))
            self.frameless_action.setChecked(
                bool(self.config.get("general.frameless", False)))
            self.subs_enabled_action.setChecked(
                bool(self.config.get("subtitles.enabled", True)))
            self.deinterlace_action.setChecked(
                bool(self.config.get("video.deinterlace", False)))
            self._apply_window_flags()
            self.apply_appearance()
            self.apply_playback_settings()
            self.config.save()
            self._status("Preferences saved", 2500)

    def open_hotkeys(self):
        dialog = HotkeyEditorDialog(self.config.data.get("hotkeys", {}), parent=self)
        if dialog.exec():
            self.config.set("hotkeys", dialog.bindings)
            self.config.save()
            self._rebuild_hotkeys()
            self._status("Hotkeys saved", 2500)

    def show_about(self):
        QMessageBox.about(
            self, "About OmniPlayer",
            f"<b>OmniPlayer {__version__}</b><br>"
            "Open-source, highly customizable media player for "
            "Windows, macOS and Linux.<br><br>"
            f"Engine: {self.engine.display_name}<br>"
            "License: GPL-3.0-or-later<br><br>"
            "OmniPlayer is an independent project, not affiliated with "
            "PotPlayer/Kakao, and contains none of its code or assets.")

    # --------------------------------------------------------------- events
    def _status(self, message: str, timeout: int = 4000):
        self.statusBar().showMessage(message, timeout)

    def _restore_window(self):
        if self.config.get("general.frameless", False) or \
                self.config.get("general.always_on_top", False):
            self._apply_window_flags()
        if not self.config.get("general.remember_window", True):
            self.resize(1100, 680)
            return
        geometry = self.config.get("window.geometry", "")
        restored = False
        if geometry:
            try:
                restored = self.restoreGeometry(
                    QByteArray(base64.b64decode(geometry)))
            except Exception:
                restored = False
        if not restored:
            width = int(self.config.get("window.width", 1100))
            height = int(self.config.get("window.height", 680))
            self.resize(width, height)
            x, y = int(self.config.get("window.x", -1)), int(self.config.get("window.y", -1))
            if x >= 0 and y >= 0:
                self.move(x, y)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._attached:
            self._attached = True
            self.engine.attach()
            self.apply_playback_settings()
            if self._initial_files:
                files, self._initial_files = self._initial_files, []
                QTimer.singleShot(100, lambda: self.open_paths(files))

    def closeEvent(self, event):
        self._save_resume()
        if self.config.get("general.remember_window", True) and not self._mini:
            self.config.set("window.geometry",
                            base64.b64encode(bytes(self.saveGeometry())).decode())
            pos, size = self.pos(), self.size()
            self.config.set("window.x", pos.x())
            self.config.set("window.y", pos.y())
            self.config.set("window.width", size.width())
            self.config.set("window.height", size.height())
        self.config.set("playback.repeat_mode", self.playlist.repeat_mode)
        self.config.set("playback.shuffle", self.playlist.shuffle)
        self.config.save()
        self.engine.shutdown()
        super().closeEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = []
        for url in event.mimeData().urls():
            paths.append(url.toLocalFile() if url.isLocalFile() else url.toString())
        if paths:
            self.open_paths(paths)
            event.acceptProposedAction()

    def eventFilter(self, obj, event):
        if obj is getattr(self, "_video_widget", None):
            if event.type() == QEvent.Type.MouseButtonDblClick:
                self.toggle_fullscreen()
                return True
            if event.type() == QEvent.Type.Wheel:
                delta = 1 if event.angleDelta().y() > 0 else -1
                self.adjust_volume(delta * int(
                    self.config.get("playback.volume_step", 5)))
                return True
        if obj is getattr(self, "playlist_list", None) \
                and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.remove_selected()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                row = self.playlist_list.currentRow()
                if row >= 0:
                    self.play_index(row)
                return True
        return super().eventFilter(obj, event)
