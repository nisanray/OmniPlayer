"""Per-file bookmarks (no Qt).

Stored inside the config dict as {path: [{"time": seconds, "label": str}]}
so they persist with everything else.
"""
from __future__ import annotations

from .timefmt import format_time


class Bookmarks:
    def __init__(self, store: dict | None = None):
        self.store: dict = store if isinstance(store, dict) else {}

    def list(self, path: str) -> list[dict]:
        entries = self.store.get(path, [])
        clean = []
        for entry in entries if isinstance(entries, list) else []:
            try:
                clean.append({"time": float(entry["time"]),
                              "label": str(entry.get("label", ""))})
            except (KeyError, TypeError, ValueError):
                continue
        return sorted(clean, key=lambda e: e["time"])

    def add(self, path: str, seconds: float, label: str = "") -> dict:
        entry = {"time": round(max(0.0, float(seconds)), 2),
                 "label": label or format_time(seconds)}
        entries = [e for e in self.list(path) if abs(e["time"] - entry["time"]) > 0.5]
        entries.append(entry)
        entries.sort(key=lambda e: e["time"])
        self.store[path] = entries
        return entry

    def delete(self, path: str, seconds: float) -> bool:
        entries = self.list(path)
        kept = [e for e in entries if abs(e["time"] - float(seconds)) > 0.5]
        if len(kept) == len(entries):
            return False
        if kept:
            self.store[path] = kept
        else:
            self.store.pop(path, None)
        return True

    def clear(self, path: str) -> None:
        self.store.pop(path, None)

    def next_after(self, path: str, seconds: float) -> dict | None:
        for entry in self.list(path):
            if entry["time"] > seconds + 0.5:
                return entry
        return None

    def previous_before(self, path: str, seconds: float) -> dict | None:
        found = None
        for entry in self.list(path):
            if entry["time"] < seconds - 0.5:
                found = entry
        return found
