"""JSON configuration persisted in the per-user config directory (no Qt).

Config is a plain nested dict merged over DEFAULTS, so new settings in
later versions never break an old config file, and unknown keys a user
added by hand are preserved.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

from .hotkeys import DEFAULT_HOTKEYS

APP_DIR_NAME = "OmniPlayer"

DEFAULTS: dict = {
    "general": {
        "engine": "auto",            # auto | mpv | qt
        "language": "en",
        "recent_limit": 30,
        "resume_playback": True,
        "remember_window": True,
        "frameless": False,
        "always_on_top": False,
        "screenshot_dir": "",        # empty -> ~/Pictures/OmniPlayer
        "screenshot_format": "png",  # png | jpg
    },
    "playback": {
        "volume": 80,                # 0..100 (mpv allows up to 150 via boost)
        "muted": False,
        "speed": 1.0,
        "seek_step": 5,              # seconds, arrow keys
        "seek_step_big": 30,         # seconds, Ctrl+arrows
        "volume_step": 5,
        "autoplay_next": True,
        "repeat_mode": "off",        # off | all | one
        "shuffle": False,
    },
    "video": {
        "brightness": 0,             # -100..100 (mpv)
        "contrast": 0,
        "saturation": 0,
        "hue": 0,
        "gamma": 0,
        "sharpness": 0,              # 0..100 (mpv unsharp)
        "aspect_ratio": "auto",      # auto | 16:9 | 4:3 | 21:9 | 1:1 | stretch
        "deinterlace": False,
    },
    "audio": {
        "equalizer_enabled": False,
        # 10 bands: 31, 62, 125, 250, 500, 1k, 2k, 4k, 8k, 16k Hz, dB -12..12
        "equalizer_bands": [0.0] * 10,
        "equalizer_preset": "Flat",
        "audio_delay": 0.0,          # seconds (mpv)
        "normalize": False,
    },
    "subtitles": {
        "enabled": True,
        "delay": 0.0,                # seconds
        "font_size": 42,             # mpv sub-font-size scale
        "color": "#FFFFFF",
        "position": 100,             # mpv sub-pos 0..100 (100 = bottom)
        "auto_load_sidecar": True,
    },
    "playlist": {
        "visible": True,
        "recursive_folder_scan": False,
        "clear_on_open": False,
    },
    "appearance": {
        "skin": "midnight",
        "accent_color": "",          # empty -> skin's accent
        "opacity": 1.0,              # 0.5..1.0 window opacity
        "font_size": 13,
        "show_toolbar": True,
        "toolbar_position": "top",   # top | bottom
        "show_statusbar": True,
        "toolbar_items": {
            "open": True, "play": True, "stop": True, "prev": True,
            "next": True, "playlist": True, "fullscreen": True,
            "screenshot": True, "preferences": True,
        },
    },
    "window": {
        "geometry": "",              # base64 Qt geometry blob
        "x": -1, "y": -1, "width": 1100, "height": 680,
        "mini_mode": False,
    },
    "hotkeys": dict(DEFAULT_HOTKEYS),
    "recent_files": [],
    "resume_positions": {},          # path -> seconds
    "bookmarks": {},                 # path -> [{time, label}]
}


def config_dir() -> Path:
    """Per-user config directory for the current OS."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR_NAME


def default_screenshot_dir() -> Path:
    return Path.home() / "Pictures" / APP_DIR_NAME


def deep_merge(base: dict, override: dict) -> dict:
    """Return *base* with *override* merged in recursively (new dict)."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class Config:
    """Load/save the JSON config; attribute-style dotted access."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_dir() / "config.json"
        self.data: dict = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            self.data = deep_merge(DEFAULTS, raw)

    def save(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            tmp.replace(self.path)
            return True
        except OSError:
            return False

    def get(self, dotted: str, default=None):
        node = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value) -> None:
        parts = dotted.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value

    # -- recent files ------------------------------------------------------
    def add_recent(self, item: str) -> None:
        recent = [r for r in self.data.get("recent_files", []) if r != item]
        recent.insert(0, item)
        limit = int(self.get("general.recent_limit", 30) or 30)
        self.data["recent_files"] = recent[:max(1, limit)]

    def clear_recent(self) -> None:
        self.data["recent_files"] = []

    # -- resume positions --------------------------------------------------
    def set_resume(self, item: str, seconds: float, duration: float = 0.0) -> None:
        positions = self.data.setdefault("resume_positions", {})
        # Finished (or barely started) files restart from the beginning.
        if seconds < 5 or (duration and seconds > duration - 10):
            positions.pop(item, None)
        else:
            positions[item] = round(float(seconds), 2)

    def get_resume(self, item: str) -> float:
        try:
            return float(self.data.get("resume_positions", {}).get(item, 0.0))
        except (TypeError, ValueError):
            return 0.0

    def reset(self) -> None:
        self.data = copy.deepcopy(DEFAULTS)
