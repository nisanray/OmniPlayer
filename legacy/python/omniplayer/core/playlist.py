"""Playlist model + M3U/M3U8 read/write (no Qt)."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

from .media import display_name, is_url

REPEAT_MODES = ("off", "all", "one")


@dataclass
class PlaylistItem:
    path: str
    title: str = ""
    duration: float = 0.0  # seconds, 0 = unknown

    def __post_init__(self):
        if not self.title:
            self.title = display_name(self.path)


@dataclass
class Playlist:
    items: list[PlaylistItem] = field(default_factory=list)
    current_index: int = -1
    repeat_mode: str = "off"
    shuffle: bool = False
    _rng: random.Random = field(default_factory=random.Random, repr=False)

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    @property
    def current(self) -> PlaylistItem | None:
        if 0 <= self.current_index < len(self.items):
            return self.items[self.current_index]
        return None

    def add(self, paths, *, dedupe: bool = False) -> int:
        """Append paths (str or PlaylistItem). Returns how many were added."""
        if isinstance(paths, (str, PlaylistItem)):
            paths = [paths]
        existing = {i.path for i in self.items} if dedupe else set()
        added = 0
        for entry in paths:
            item = entry if isinstance(entry, PlaylistItem) else PlaylistItem(str(entry))
            if dedupe and item.path in existing:
                continue
            self.items.append(item)
            existing.add(item.path)
            added += 1
        return added

    def remove(self, index: int) -> PlaylistItem | None:
        if not 0 <= index < len(self.items):
            return None
        item = self.items.pop(index)
        if index < self.current_index:
            self.current_index -= 1
        elif index == self.current_index:
            self.current_index = min(index, len(self.items) - 1)
        return item

    def clear(self) -> None:
        self.items.clear()
        self.current_index = -1

    def move(self, src: int, dst: int) -> bool:
        if not (0 <= src < len(self.items) and 0 <= dst < len(self.items)) or src == dst:
            return False
        item = self.items.pop(src)
        self.items.insert(dst, item)
        if self.current_index == src:
            self.current_index = dst
        elif src < self.current_index <= dst:
            self.current_index -= 1
        elif dst <= self.current_index < src:
            self.current_index += 1
        return True

    def set_current(self, index: int) -> PlaylistItem | None:
        if 0 <= index < len(self.items):
            self.current_index = index
            return self.items[index]
        return None

    def index_of(self, path: str) -> int:
        for i, item in enumerate(self.items):
            if item.path == path:
                return i
        return -1

    def set_repeat_mode(self, mode: str) -> str:
        self.repeat_mode = mode if mode in REPEAT_MODES else "off"
        return self.repeat_mode

    def cycle_repeat(self) -> str:
        idx = REPEAT_MODES.index(self.repeat_mode) if self.repeat_mode in REPEAT_MODES else 0
        return self.set_repeat_mode(REPEAT_MODES[(idx + 1) % len(REPEAT_MODES)])

    def next_index(self, *, auto: bool = False) -> int:
        """Index to play next, or -1 to stop. *auto* = track ended by itself
        (repeat-one only applies then, not to a manual Next press)."""
        if not self.items:
            return -1
        if auto and self.repeat_mode == "one" and self.current_index >= 0:
            return self.current_index
        if self.shuffle and len(self.items) > 1:
            choices = [i for i in range(len(self.items)) if i != self.current_index]
            return self._rng.choice(choices)
        nxt = self.current_index + 1
        if nxt < len(self.items):
            return nxt
        return 0 if self.repeat_mode == "all" else -1

    def previous_index(self) -> int:
        if not self.items:
            return -1
        prev = self.current_index - 1
        if prev >= 0:
            return prev
        return len(self.items) - 1 if self.repeat_mode == "all" else -1


# --------------------------------------------------------------------------
# M3U / M3U8
# --------------------------------------------------------------------------

def parse_m3u(text: str, base_dir: str | Path | None = None) -> list[PlaylistItem]:
    items: list[PlaylistItem] = []
    pending_title = ""
    pending_duration = 0.0
    base = Path(base_dir) if base_dir else None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            meta = line[len("#EXTINF:"):]
            duration_text, _, title = meta.partition(",")
            try:
                pending_duration = max(0.0, float(duration_text.strip()))
            except ValueError:
                pending_duration = 0.0
            pending_title = title.strip()
            continue
        if line.startswith("#"):
            continue
        path = line
        if base is not None and not is_url(path) and not Path(path).is_absolute():
            path = str(base / path)
        items.append(PlaylistItem(path=path, title=pending_title,
                                  duration=pending_duration))
        pending_title, pending_duration = "", 0.0
    return items


def load_m3u(file_path: str | Path) -> list[PlaylistItem]:
    path = Path(file_path)
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    return parse_m3u(text, base_dir=path.parent)


def render_m3u(items) -> str:
    lines = ["#EXTM3U"]
    for item in items:
        if not isinstance(item, PlaylistItem):
            item = PlaylistItem(str(item))
        duration = int(item.duration) if item.duration else -1
        lines.append(f"#EXTINF:{duration},{item.title}")
        lines.append(item.path)
    return "\n".join(lines) + "\n"


def save_m3u(items, file_path: str | Path) -> None:
    Path(file_path).write_text(render_m3u(items), encoding="utf-8")
