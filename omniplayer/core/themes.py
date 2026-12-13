"""Skin/theme engine (no Qt).

A skin is an editable JSON file in skins/ with a ``colors`` map. This
module validates skins and renders them to a Qt stylesheet (QSS) string;
the UI layer just applies the string, so skin logic is testable headless.

Users can copy any bundled skin JSON, edit the colors, drop it in the
skins folder (repo skins/ or <config dir>/skins/) and pick it in
Preferences -> Skins. No code changes needed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

REQUIRED_COLORS = (
    "background", "surface", "surface_alt", "text", "text_muted",
    "accent", "accent_text", "border", "video_background",
    "slider_track", "selection",
)

DEFAULT_SKIN: dict = {
    "name": "Midnight",
    "id": "midnight",
    "author": "OmniPlayer",
    "description": "Dark blue-grey skin (built-in fallback).",
    "colors": {
        "background": "#14171c",
        "surface": "#1d2129",
        "surface_alt": "#262c38",
        "text": "#e8ecf3",
        "text_muted": "#9aa5b5",
        "accent": "#3d8bfd",
        "accent_text": "#ffffff",
        "border": "#313a4a",
        "video_background": "#000000",
        "slider_track": "#39424f",
        "selection": "#2c4a73",
    },
    "radius": 8,
    "font_family": "",
}

_HEX = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?([0-9a-fA-F]{2})?$")


def is_hex_color(value) -> bool:
    return isinstance(value, str) and bool(_HEX.match(value.strip()))


def validate_skin(raw) -> dict:
    """Return a complete skin dict, filling gaps from DEFAULT_SKIN and
    dropping invalid colors. Never raises on bad user input."""
    skin = json.loads(json.dumps(DEFAULT_SKIN))  # deep copy
    if not isinstance(raw, dict):
        return skin
    for key in ("name", "id", "author", "description", "font_family"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            skin[key] = raw[key].strip()
    if isinstance(raw.get("radius"), (int, float)):
        skin["radius"] = max(0, min(24, int(raw["radius"])))
    colors = raw.get("colors")
    if isinstance(colors, dict):
        for key in REQUIRED_COLORS:
            if is_hex_color(colors.get(key)):
                skin["colors"][key] = colors[key].strip()
    return skin


def load_skin_file(path: str | Path) -> dict | None:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    skin = validate_skin(raw)
    if not isinstance(raw, dict) or not raw.get("id"):
        skin["id"] = Path(path).stem
    return skin


def discover_skins(*directories) -> dict[str, dict]:
    """id -> skin, scanning directories in order (later wins, so a user
    skin in the config dir overrides a bundled one with the same id)."""
    skins: dict[str, dict] = {DEFAULT_SKIN["id"]: validate_skin(DEFAULT_SKIN)}
    for directory in directories:
        folder = Path(directory)
        if not folder.is_dir():
            continue
        for file in sorted(folder.glob("*.json")):
            skin = load_skin_file(file)
            if skin:
                skins[skin["id"]] = skin
    return skins


def bundled_skins_dir() -> Path:
    """skins/ next to the package (repo root in a checkout, _MEIPASS in a
    PyInstaller build)."""
    import sys
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "skins"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[2] / "skins"


def render_qss(skin: dict, *, accent_override: str = "", font_size: int = 13) -> str:
    skin = validate_skin(skin)
    c = dict(skin["colors"])
    if is_hex_color(accent_override):
        c["accent"] = accent_override.strip()
    radius = skin["radius"]
    font_size = max(9, min(24, int(font_size or 13)))
    family = skin.get("font_family") or ""
    font_rule = f'font-family: "{family}";' if family else ""
    return f"""
* {{ {font_rule} font-size: {font_size}px; color: {c['text']}; }}
QMainWindow, QDialog, QWidget#central {{ background: {c['background']}; }}
QWidget#videoArea {{ background: {c['video_background']}; }}
QWidget#titleBar {{ background: {c['surface']}; border-bottom: 1px solid {c['border']}; }}
QLabel#titleLabel {{ font-weight: 600; }}
QLabel#muted, QLabel#timeLabel, QLabel#statusLabel {{ color: {c['text_muted']}; }}
QMenuBar {{ background: {c['surface']}; border-bottom: 1px solid {c['border']}; }}
QMenuBar::item {{ padding: 5px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {c['surface_alt']}; border-radius: {radius}px; }}
QMenu {{ background: {c['surface']}; border: 1px solid {c['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 12px; border-radius: {radius}px; }}
QMenu::item:selected {{ background: {c['selection']}; }}
QMenu::item:disabled {{ color: {c['text_muted']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
QToolBar {{ background: {c['surface']}; border: none; spacing: 4px; padding: 4px; }}
QToolButton, QPushButton {{
    background: {c['surface_alt']}; border: 1px solid {c['border']};
    border-radius: {radius}px; padding: 5px 10px;
}}
QToolButton:hover, QPushButton:hover {{ border-color: {c['accent']}; }}
QToolButton:checked, QPushButton:checked, QPushButton#primary {{
    background: {c['accent']}; color: {c['accent_text']}; border-color: {c['accent']};
}}
QPushButton:disabled, QToolButton:disabled {{ color: {c['text_muted']}; }}
QPushButton#windowButton {{ background: transparent; border: none; padding: 4px 12px; }}
QPushButton#windowButton:hover {{ background: {c['surface_alt']}; }}
QPushButton#closeButton {{ background: transparent; border: none; padding: 4px 12px; }}
QPushButton#closeButton:hover {{ background: #c42b1c; color: #ffffff; }}
QDockWidget {{ background: {c['surface']}; }}
QDockWidget::title {{ background: {c['surface']}; padding: 6px; }}
QListWidget, QTableWidget, QTreeWidget {{
    background: {c['surface']}; border: 1px solid {c['border']};
    border-radius: {radius}px; outline: none;
}}
QListWidget::item {{ padding: 5px 8px; border-radius: {radius}px; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: {c['selection']}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {c['surface']}; border: 1px solid {c['border']};
    border-radius: {radius}px; padding: 4px 8px;
}}
QComboBox::drop-down {{ border: none; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; selection-background-color: {c['selection']}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: {radius}px; background: {c['surface']}; }}
QTabBar::tab {{ background: {c['surface_alt']}; padding: 6px 14px; border-top-left-radius: {radius}px; border-top-right-radius: {radius}px; }}
QTabBar::tab:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: {radius}px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c['text_muted']}; }}
QSlider::groove:horizontal {{ height: 6px; background: {c['slider_track']}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    width: 14px; height: 14px; margin: -4px 0; border-radius: 7px;
    background: {c['accent']}; border: 2px solid {c['background']};
}}
QSlider::groove:vertical {{ width: 6px; background: {c['slider_track']}; border-radius: 3px; }}
QSlider::sub-page:vertical {{ background: {c['accent']}; border-radius: 3px; }}
QSlider::handle:vertical {{
    width: 14px; height: 14px; margin: 0 -4px; border-radius: 7px;
    background: {c['accent']}; border: 2px solid {c['background']};
}}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {c['slider_track']}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {c['slider_track']}; border-radius: 5px; min-width: 30px; }}
QStatusBar {{ background: {c['surface']}; color: {c['text_muted']}; }}
QToolTip {{ background: {c['surface_alt']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px; }}
"""
