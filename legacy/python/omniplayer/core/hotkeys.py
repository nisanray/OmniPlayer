"""Remappable hotkey definitions (no Qt).

Keys use Qt key-sequence syntax ("Space", "Ctrl+O", "Shift+Left") because
the UI layer feeds them straight to QKeySequence, but this module itself
stays Qt-free so conflict detection is unit-testable.
"""
from __future__ import annotations

# action id -> (human label, default key sequence)
ACTIONS: dict[str, tuple[str, str]] = {
    "play_pause": ("Play / Pause", "Space"),
    "stop": ("Stop", "S"),
    "seek_forward": ("Seek forward", "Right"),
    "seek_backward": ("Seek backward", "Left"),
    "seek_forward_big": ("Seek forward (big)", "Ctrl+Right"),
    "seek_backward_big": ("Seek backward (big)", "Ctrl+Left"),
    "volume_up": ("Volume up", "Up"),
    "volume_down": ("Volume down", "Down"),
    "mute": ("Mute / Unmute", "M"),
    "fullscreen": ("Fullscreen", "F"),
    "exit_fullscreen": ("Exit fullscreen / mini mode", "Escape"),
    "next": ("Next item", "PageDown"),
    "previous": ("Previous item", "PageUp"),
    "open_file": ("Open file(s)", "Ctrl+O"),
    "open_folder": ("Open folder", "Ctrl+Shift+O"),
    "open_url": ("Open URL", "Ctrl+U"),
    "playlist_toggle": ("Show / hide playlist", "P"),
    "mini_mode": ("Mini mode", "Ctrl+M"),
    "always_on_top": ("Always on top", "T"),
    "screenshot": ("Capture frame", "Ctrl+E"),
    "speed_up": ("Speed up", "C"),
    "speed_down": ("Speed down", "X"),
    "speed_reset": ("Speed reset (1.0x)", "Z"),
    "ab_repeat": ("A-B repeat (set A / set B / clear)", "R"),
    "bookmark_add": ("Add bookmark", "Ctrl+B"),
    "bookmark_list": ("Bookmarks", "B"),
    "subtitle_delay_minus": ("Subtitle delay -0.1s", "Shift+Left"),
    "subtitle_delay_plus": ("Subtitle delay +0.1s", "Shift+Right"),
    "audio_delay_minus": ("Audio delay -0.1s", "Shift+Down"),
    "audio_delay_plus": ("Audio delay +0.1s", "Shift+Up"),
    "preferences": ("Preferences", "Ctrl+,"),
    "quit": ("Quit", "Ctrl+Q"),
}

DEFAULT_HOTKEYS: dict[str, str] = {action: key for action, (_label, key) in ACTIONS.items()}


def normalize_key(key: str) -> str:
    """Canonical form for comparison: 'ctrl + o' -> 'Ctrl+O'."""
    if not key:
        return ""
    parts = [p.strip() for p in str(key).split("+") if p.strip()]
    modifiers = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt",
                 "shift": "Shift", "meta": "Meta", "cmd": "Meta", "super": "Meta"}
    out = []
    for part in parts:
        low = part.lower()
        if low in modifiers:
            out.append(modifiers[low])
        elif len(part) == 1:
            out.append(part.upper())
        else:
            out.append(part[:1].upper() + part[1:])
    # Stable modifier order so Ctrl+Shift+O == Shift+Ctrl+O.
    order = {"Ctrl": 0, "Alt": 1, "Shift": 2, "Meta": 3}
    mods = sorted([p for p in out if p in order], key=lambda p: order[p])
    rest = [p for p in out if p not in order]
    return "+".join(mods + rest)


def merge_hotkeys(saved: dict | None) -> dict[str, str]:
    """Defaults overlaid with the user's saved bindings (unknown dropped)."""
    merged = dict(DEFAULT_HOTKEYS)
    for action, key in (saved or {}).items():
        if action in merged and isinstance(key, str):
            merged[action] = normalize_key(key) if key else ""
    return merged


def find_conflicts(bindings: dict[str, str]) -> dict[str, list[str]]:
    """key sequence -> [actions] for every sequence bound more than once."""
    by_key: dict[str, list[str]] = {}
    for action, key in bindings.items():
        norm = normalize_key(key)
        if norm:
            by_key.setdefault(norm, []).append(action)
    return {k: sorted(v) for k, v in by_key.items() if len(v) > 1}
