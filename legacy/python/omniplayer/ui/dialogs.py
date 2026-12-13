"""Dialogs: Preferences, Hotkey editor, Video adjustment, Equalizer,
Bookmarks. All settings round-trip through the core Config object."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QSlider, QSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..core.equalizer import BAND_LABELS, PRESETS, sanitize_bands
from ..core.hotkeys import ACTIONS, DEFAULT_HOTKEYS, find_conflicts, merge_hotkeys, normalize_key
from ..core.timefmt import format_time


def _slider_row(label: str, low: int, high: int, value: int):
    row = QHBoxLayout()
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(low, high)
    slider.setValue(int(value))
    value_label = QLabel(str(int(value)))
    value_label.setMinimumWidth(36)
    value_label.setAlignment(Qt.AlignmentFlag.AlignRight)
    slider.valueChanged.connect(lambda v: value_label.setText(str(v)))
    row.addWidget(QLabel(label))
    row.addWidget(slider, 1)
    row.addWidget(value_label)
    return row, slider


# ---------------------------------------------------------------------------
class HotkeyEditorDialog(QDialog):
    """Edit every action's key sequence; conflicts block saving."""

    def __init__(self, bindings: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Hotkeys")
        self.resize(560, 560)
        self.bindings = merge_hotkeys(bindings)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Click a key field and press the new shortcut. "
            "Clear a field to unbind an action."))
        self.table = QTableWidget(len(ACTIONS), 2)
        self.table.setHorizontalHeaderLabels(["Action", "Shortcut"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self._editors: dict[str, QKeySequenceEdit] = {}
        for row, (action, (label, _default)) in enumerate(ACTIONS.items()):
            item = QTableWidgetItem(label)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, item)
            editor = QKeySequenceEdit(QKeySequence(self.bindings.get(action, "")))
            self._editors[action] = editor
            self.table.setCellWidget(row, 1, editor)
        layout.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self._reset)
        buttons.addWidget(reset)
        buttons.addStretch(1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        buttons.addWidget(box)
        layout.addLayout(buttons)

    def _reset(self):
        for action, editor in self._editors.items():
            editor.setKeySequence(QKeySequence(DEFAULT_HOTKEYS[action]))

    def _accept(self):
        bindings = {}
        for action, editor in self._editors.items():
            sequence = editor.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
            # QKeySequenceEdit can capture a chord sequence; keep first part.
            bindings[action] = normalize_key(sequence.split(",")[0].strip())
        conflicts = find_conflicts(bindings)
        if conflicts:
            lines = []
            for key, actions in sorted(conflicts.items()):
                names = ", ".join(ACTIONS[a][0] for a in actions)
                lines.append(f"{key}: {names}")
            QMessageBox.warning(
                self, "Hotkey conflicts",
                "These shortcuts are bound to more than one action:\n\n"
                + "\n".join(lines))
            return
        self.bindings = bindings
        self.accept()


# ---------------------------------------------------------------------------
class VideoAdjustDialog(QDialog):
    FIELDS = [("brightness", "Brightness", -100, 100),
              ("contrast", "Contrast", -100, 100),
              ("saturation", "Saturation", -100, 100),
              ("hue", "Hue", -100, 100),
              ("gamma", "Gamma", -100, 100),
              ("sharpness", "Sharpness", 0, 100)]

    def __init__(self, values: dict, supported: bool, on_change, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Video Adjustment")
        self.on_change = on_change
        layout = QVBoxLayout(self)
        if not supported:
            layout.addWidget(QLabel(
                "⚠ The current engine cannot apply video adjustment. "
                "Values are stored and will apply with the libmpv engine."))
        self._sliders = {}
        for key, label, low, high in self.FIELDS:
            row, slider = _slider_row(label, low, high, values.get(key, 0))
            slider.valueChanged.connect(lambda _v: self._emit())
            self._sliders[key] = slider
            layout.addLayout(row)
        buttons = QHBoxLayout()
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset)
        buttons.addWidget(reset)
        buttons.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    def values(self) -> dict:
        return {key: slider.value() for key, slider in self._sliders.items()}

    def _emit(self):
        self.on_change(self.values())

    def _reset(self):
        for slider in self._sliders.values():
            slider.blockSignals(True)
            slider.setValue(0)
            slider.blockSignals(False)
        self._emit()


# ---------------------------------------------------------------------------
class EqualizerDialog(QDialog):
    def __init__(self, bands, enabled: bool, normalize: bool, preset: str,
                 supported: bool, on_change, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Audio Equalizer")
        self.on_change = on_change
        layout = QVBoxLayout(self)
        if not supported:
            layout.addWidget(QLabel(
                "⚠ The current engine cannot apply an equalizer. "
                "Settings are stored and will apply with the libmpv engine."))
        top = QHBoxLayout()
        self.enabled_box = QCheckBox("Enabled")
        self.enabled_box.setChecked(bool(enabled))
        self.enabled_box.toggled.connect(lambda _v: self._emit())
        top.addWidget(self.enabled_box)
        self.normalize_box = QCheckBox("Normalize loudness")
        self.normalize_box.setChecked(bool(normalize))
        self.normalize_box.toggled.connect(lambda _v: self._emit())
        top.addWidget(self.normalize_box)
        top.addWidget(QLabel("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(list(PRESETS) + ["Custom"])
        self.preset_combo.setCurrentText(preset if preset in PRESETS else "Custom")
        self.preset_combo.currentTextChanged.connect(self._apply_preset)
        top.addWidget(self.preset_combo)
        top.addStretch(1)
        layout.addLayout(top)

        bands_row = QHBoxLayout()
        self._sliders = []
        for label, gain in zip(BAND_LABELS, sanitize_bands(bands)):
            column = QVBoxLayout()
            value_label = QLabel(f"{gain:+.0f}")
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            slider = QSlider(Qt.Orientation.Vertical)
            slider.setRange(-12, 12)
            slider.setValue(int(round(gain)))
            slider.setMinimumHeight(160)
            slider.valueChanged.connect(
                lambda v, lbl=value_label: (lbl.setText(f"{v:+d}"), self._emit()))
            column.addWidget(value_label)
            column.addWidget(slider, 1)
            freq = QLabel(label)
            freq.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(freq)
            bands_row.addLayout(column)
            self._sliders.append(slider)
        layout.addLayout(bands_row)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

    def bands(self) -> list[float]:
        return [float(s.value()) for s in self._sliders]

    def _apply_preset(self, name: str):
        if name not in PRESETS:
            return
        for slider, gain in zip(self._sliders, PRESETS[name]):
            slider.blockSignals(True)
            slider.setValue(int(gain))
            slider.blockSignals(False)
        # Refresh value labels by re-emitting through a tiny nudge-free path.
        self._emit()

    def _emit(self):
        self.on_change(self.bands(), self.enabled_box.isChecked(),
                       self.normalize_box.isChecked(),
                       self.preset_combo.currentText())


# ---------------------------------------------------------------------------
class BookmarksDialog(QDialog):
    def __init__(self, title: str, entries: list[dict], on_jump, on_delete,
                 on_clear, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bookmarks")
        self.resize(420, 360)
        self.on_jump, self.on_delete, self.on_clear = on_jump, on_delete, on_clear
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(title or "No media loaded"))
        self.list = QListWidget()
        for entry in entries:
            item = QListWidgetItem(f"{format_time(entry['time'])}   {entry.get('label', '')}")
            item.setData(Qt.ItemDataRole.UserRole, entry["time"])
            self.list.addItem(item)
        self.list.itemDoubleClicked.connect(lambda _i: self._jump())
        layout.addWidget(self.list, 1)
        if not entries:
            layout.addWidget(QLabel("No bookmarks yet. Press Ctrl+B while playing to add one."))
        row = QHBoxLayout()
        jump = QPushButton("Jump")
        jump.clicked.connect(self._jump)
        delete = QPushButton("Delete")
        delete.clicked.connect(self._delete)
        clear = QPushButton("Clear all")
        clear.clicked.connect(self._clear)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        for button in (jump, delete, clear, close):
            row.addWidget(button)
        layout.addLayout(row)

    def _selected_time(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _jump(self):
        seconds = self._selected_time()
        if seconds is not None:
            self.on_jump(float(seconds))
            self.accept()

    def _delete(self):
        seconds = self._selected_time()
        if seconds is not None:
            self.on_delete(float(seconds))
            self.list.takeItem(self.list.currentRow())

    def _clear(self):
        self.on_clear()
        self.list.clear()


# ---------------------------------------------------------------------------
class PreferencesDialog(QDialog):
    """Multi-page preferences. Writes into config.data on OK; the main
    window applies everything afterwards."""

    def __init__(self, config, skins: dict, engine_display: str,
                 open_hotkeys, open_video_adjust, open_equalizer, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.resize(640, 560)
        self.config = config
        self.skins = skins
        self._open_hotkeys = open_hotkeys
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._general_page(engine_display), "General")
        self.tabs.addTab(self._playback_page(), "Playback")
        self.tabs.addTab(self._video_page(open_video_adjust), "Video")
        self.tabs.addTab(self._audio_page(open_equalizer), "Audio")
        self.tabs.addTab(self._subtitles_page(), "Subtitles")
        self.tabs.addTab(self._playlist_page(), "Playlist")
        self.tabs.addTab(self._hotkeys_page(), "Hotkeys")
        self.tabs.addTab(self._skins_page(), "Skins")
        layout.addWidget(self.tabs, 1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._save_and_accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    # -- page builders ------------------------------------------------------
    def _page(self):
        page = QWidget()
        form = QFormLayout(page)
        return page, form

    def _general_page(self, engine_display: str):
        cfg = self.config
        page, form = self._page()
        form.addRow(QLabel(f"Current engine: <b>{engine_display}</b>"))
        self.engine_combo = QComboBox()
        self.engine_combo.addItems(["auto", "mpv", "qt"])
        self.engine_combo.setCurrentText(cfg.get("general.engine", "auto"))
        form.addRow("Engine (restart to apply):", self.engine_combo)
        self.resume_box = QCheckBox("Resume playback position per file")
        self.resume_box.setChecked(bool(cfg.get("general.resume_playback", True)))
        form.addRow(self.resume_box)
        self.remember_box = QCheckBox("Remember window size/position")
        self.remember_box.setChecked(bool(cfg.get("general.remember_window", True)))
        form.addRow(self.remember_box)
        self.frameless_box = QCheckBox("Frameless window with custom title bar")
        self.frameless_box.setChecked(bool(cfg.get("general.frameless", False)))
        form.addRow(self.frameless_box)
        self.on_top_box = QCheckBox("Always on top")
        self.on_top_box.setChecked(bool(cfg.get("general.always_on_top", False)))
        form.addRow(self.on_top_box)
        shot_row = QHBoxLayout()
        self.screenshot_dir = QLineEdit(cfg.get("general.screenshot_dir", ""))
        self.screenshot_dir.setPlaceholderText("Default: ~/Pictures/OmniPlayer")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_screenshot_dir)
        shot_row.addWidget(self.screenshot_dir, 1)
        shot_row.addWidget(browse)
        form.addRow("Screenshot folder:", shot_row)
        self.screenshot_format = QComboBox()
        self.screenshot_format.addItems(["png", "jpg"])
        self.screenshot_format.setCurrentText(cfg.get("general.screenshot_format", "png"))
        form.addRow("Screenshot format:", self.screenshot_format)
        self.recent_limit = QSpinBox()
        self.recent_limit.setRange(1, 200)
        self.recent_limit.setValue(int(cfg.get("general.recent_limit", 30)))
        form.addRow("Recent files kept:", self.recent_limit)
        return page

    def _playback_page(self):
        cfg = self.config
        page, form = self._page()
        self.seek_step = QSpinBox(); self.seek_step.setRange(1, 120)
        self.seek_step.setValue(int(cfg.get("playback.seek_step", 5)))
        form.addRow("Seek step, arrow keys (seconds):", self.seek_step)
        self.seek_big = QSpinBox(); self.seek_big.setRange(5, 600)
        self.seek_big.setValue(int(cfg.get("playback.seek_step_big", 30)))
        form.addRow("Big seek step, Ctrl+arrows (seconds):", self.seek_big)
        self.volume_step = QSpinBox(); self.volume_step.setRange(1, 50)
        self.volume_step.setValue(int(cfg.get("playback.volume_step", 5)))
        form.addRow("Volume step:", self.volume_step)
        self.autoplay_box = QCheckBox("Play next playlist item automatically")
        self.autoplay_box.setChecked(bool(cfg.get("playback.autoplay_next", True)))
        form.addRow(self.autoplay_box)
        self.repeat_combo = QComboBox()
        self.repeat_combo.addItems(["off", "all", "one"])
        self.repeat_combo.setCurrentText(cfg.get("playback.repeat_mode", "off"))
        form.addRow("Repeat mode:", self.repeat_combo)
        self.shuffle_box = QCheckBox("Shuffle playlist")
        self.shuffle_box.setChecked(bool(cfg.get("playback.shuffle", False)))
        form.addRow(self.shuffle_box)
        return page

    def _video_page(self, open_video_adjust):
        cfg = self.config
        page, form = self._page()
        self.aspect_combo = QComboBox()
        self.aspect_combo.addItems(["auto", "16:9", "4:3", "21:9", "16:10", "1:1", "stretch"])
        self.aspect_combo.setCurrentText(cfg.get("video.aspect_ratio", "auto"))
        form.addRow("Aspect ratio:", self.aspect_combo)
        form.addRow(QLabel("Exact ratios need the libmpv engine; the Qt "
                           "fallback supports auto/stretch only."))
        self.deinterlace_box = QCheckBox("Deinterlace (libmpv)")
        self.deinterlace_box.setChecked(bool(cfg.get("video.deinterlace", False)))
        form.addRow(self.deinterlace_box)
        button = QPushButton("Brightness / contrast / sharpness…")
        button.clicked.connect(open_video_adjust)
        form.addRow(button)
        return page

    def _audio_page(self, open_equalizer):
        cfg = self.config
        page, form = self._page()
        button = QPushButton("10-band equalizer…")
        button.clicked.connect(open_equalizer)
        form.addRow(button)
        self.audio_delay = QDoubleSpinBox()
        self.audio_delay.setRange(-10, 10)
        self.audio_delay.setDecimals(2)
        self.audio_delay.setSingleStep(0.1)
        self.audio_delay.setValue(float(cfg.get("audio.audio_delay", 0.0)))
        form.addRow("Audio delay, seconds (libmpv):", self.audio_delay)
        return page

    def _subtitles_page(self):
        cfg = self.config
        page, form = self._page()
        self.sub_enabled = QCheckBox("Show subtitles")
        self.sub_enabled.setChecked(bool(cfg.get("subtitles.enabled", True)))
        form.addRow(self.sub_enabled)
        self.sub_auto = QCheckBox("Auto-load subtitle file next to the video")
        self.sub_auto.setChecked(bool(cfg.get("subtitles.auto_load_sidecar", True)))
        form.addRow(self.sub_auto)
        self.sub_delay = QDoubleSpinBox()
        self.sub_delay.setRange(-30, 30); self.sub_delay.setDecimals(2)
        self.sub_delay.setSingleStep(0.1)
        self.sub_delay.setValue(float(cfg.get("subtitles.delay", 0.0)))
        form.addRow("Subtitle delay, seconds:", self.sub_delay)
        self.sub_size = QSpinBox(); self.sub_size.setRange(10, 120)
        self.sub_size.setValue(int(cfg.get("subtitles.font_size", 42)))
        form.addRow("Font size (libmpv scale):", self.sub_size)
        color_row = QHBoxLayout()
        self.sub_color = QLineEdit(cfg.get("subtitles.color", "#FFFFFF"))
        pick = QPushButton("Pick…")
        pick.clicked.connect(lambda: self._pick_color(self.sub_color))
        color_row.addWidget(self.sub_color, 1)
        color_row.addWidget(pick)
        form.addRow("Text color:", color_row)
        self.sub_position = QSpinBox(); self.sub_position.setRange(0, 100)
        self.sub_position.setValue(int(cfg.get("subtitles.position", 100)))
        form.addRow("Vertical position (100 = bottom):", self.sub_position)
        form.addRow(QLabel("Subtitle styling applies with the libmpv engine; "
                           "values are stored either way."))
        return page

    def _playlist_page(self):
        cfg = self.config
        page, form = self._page()
        self.playlist_visible = QCheckBox("Show playlist dock")
        self.playlist_visible.setChecked(bool(cfg.get("playlist.visible", True)))
        form.addRow(self.playlist_visible)
        self.recursive_box = QCheckBox("Scan folders recursively")
        self.recursive_box.setChecked(bool(cfg.get("playlist.recursive_folder_scan", False)))
        form.addRow(self.recursive_box)
        self.clear_on_open = QCheckBox("Clear playlist when opening new files")
        self.clear_on_open.setChecked(bool(cfg.get("playlist.clear_on_open", False)))
        form.addRow(self.clear_on_open)
        return page

    def _hotkeys_page(self):
        page, form = self._page()
        form.addRow(QLabel("Every shortcut is remappable. Conflicts are "
                           "detected before saving."))
        button = QPushButton("Edit hotkeys…")
        button.clicked.connect(self._open_hotkeys)
        form.addRow(button)
        return page

    def _skins_page(self):
        cfg = self.config
        page, form = self._page()
        self.skin_combo = QComboBox()
        for skin_id, skin in self.skins.items():
            self.skin_combo.addItem(f"{skin['name']} ({skin_id})", skin_id)
        current = cfg.get("appearance.skin", "midnight")
        index = self.skin_combo.findData(current)
        self.skin_combo.setCurrentIndex(max(0, index))
        form.addRow("Skin:", self.skin_combo)
        form.addRow(QLabel("Skins are editable JSON files in the skins/ folder "
                           "(or <config dir>/skins/). Copy one, change colors, restart."))
        accent_row = QHBoxLayout()
        self.accent_color = QLineEdit(cfg.get("appearance.accent_color", ""))
        self.accent_color.setPlaceholderText("Empty = skin accent, e.g. #ff8800")
        pick = QPushButton("Pick…")
        pick.clicked.connect(lambda: self._pick_color(self.accent_color))
        clear = QPushButton("Clear")
        clear.clicked.connect(self.accent_color.clear)
        accent_row.addWidget(self.accent_color, 1)
        accent_row.addWidget(pick)
        accent_row.addWidget(clear)
        form.addRow("Accent color override:", accent_row)
        opacity_row, self.opacity_slider = _slider_row(
            "Window opacity %", 50, 100,
            int(float(cfg.get("appearance.opacity", 1.0)) * 100))
        form.addRow(opacity_row)
        self.font_size = QSpinBox(); self.font_size.setRange(9, 24)
        self.font_size.setValue(int(cfg.get("appearance.font_size", 13)))
        form.addRow("UI font size:", self.font_size)
        self.show_toolbar = QCheckBox("Show toolbar")
        self.show_toolbar.setChecked(bool(cfg.get("appearance.show_toolbar", True)))
        form.addRow(self.show_toolbar)
        self.toolbar_position = QComboBox()
        self.toolbar_position.addItems(["top", "bottom"])
        self.toolbar_position.setCurrentText(cfg.get("appearance.toolbar_position", "top"))
        form.addRow("Toolbar position:", self.toolbar_position)
        self.show_statusbar = QCheckBox("Show status bar")
        self.show_statusbar.setChecked(bool(cfg.get("appearance.show_statusbar", True)))
        form.addRow(self.show_statusbar)
        group = QGroupBox("Toolbar buttons")
        group_layout = QVBoxLayout(group)
        self.toolbar_items = {}
        items = cfg.get("appearance.toolbar_items", {}) or {}
        for key in ("open", "play", "stop", "prev", "next", "playlist",
                    "fullscreen", "screenshot", "preferences"):
            box = QCheckBox(key.capitalize())
            box.setChecked(bool(items.get(key, True)))
            self.toolbar_items[key] = box
            group_layout.addWidget(box)
        form.addRow(group)
        return page

    # -- helpers ------------------------------------------------------------
    def _browse_screenshot_dir(self):
        folder = QFileDialog.getExistingDirectory(self, "Screenshot folder")
        if folder:
            self.screenshot_dir.setText(folder)

    def _pick_color(self, target: QLineEdit):
        initial = QColor(target.text()) if target.text() else QColor("#ffffff")
        color = QColorDialog.getColor(initial, self, "Pick color")
        if color.isValid():
            target.setText(color.name().upper())

    def _save_and_accept(self):
        cfg = self.config
        cfg.set("general.engine", self.engine_combo.currentText())
        cfg.set("general.resume_playback", self.resume_box.isChecked())
        cfg.set("general.remember_window", self.remember_box.isChecked())
        cfg.set("general.frameless", self.frameless_box.isChecked())
        cfg.set("general.always_on_top", self.on_top_box.isChecked())
        cfg.set("general.screenshot_dir", self.screenshot_dir.text().strip())
        cfg.set("general.screenshot_format", self.screenshot_format.currentText())
        cfg.set("general.recent_limit", self.recent_limit.value())
        cfg.set("playback.seek_step", self.seek_step.value())
        cfg.set("playback.seek_step_big", self.seek_big.value())
        cfg.set("playback.volume_step", self.volume_step.value())
        cfg.set("playback.autoplay_next", self.autoplay_box.isChecked())
        cfg.set("playback.repeat_mode", self.repeat_combo.currentText())
        cfg.set("playback.shuffle", self.shuffle_box.isChecked())
        cfg.set("video.aspect_ratio", self.aspect_combo.currentText())
        cfg.set("video.deinterlace", self.deinterlace_box.isChecked())
        cfg.set("audio.audio_delay", self.audio_delay.value())
        cfg.set("subtitles.enabled", self.sub_enabled.isChecked())
        cfg.set("subtitles.auto_load_sidecar", self.sub_auto.isChecked())
        cfg.set("subtitles.delay", self.sub_delay.value())
        cfg.set("subtitles.font_size", self.sub_size.value())
        cfg.set("subtitles.color", self.sub_color.text().strip() or "#FFFFFF")
        cfg.set("subtitles.position", self.sub_position.value())
        cfg.set("playlist.visible", self.playlist_visible.isChecked())
        cfg.set("playlist.recursive_folder_scan", self.recursive_box.isChecked())
        cfg.set("playlist.clear_on_open", self.clear_on_open.isChecked())
        cfg.set("appearance.skin", self.skin_combo.currentData())
        cfg.set("appearance.accent_color", self.accent_color.text().strip())
        cfg.set("appearance.opacity", self.opacity_slider.value() / 100.0)
        cfg.set("appearance.font_size", self.font_size.value())
        cfg.set("appearance.show_toolbar", self.show_toolbar.isChecked())
        cfg.set("appearance.toolbar_position", self.toolbar_position.currentText())
        cfg.set("appearance.show_statusbar", self.show_statusbar.isChecked())
        cfg.set("appearance.toolbar_items",
                {key: box.isChecked() for key, box in self.toolbar_items.items()})
        self.accept()
