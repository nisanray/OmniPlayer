"""Playback engines: libmpv (full power) with QtMultimedia fallback."""
from __future__ import annotations

from .base import BaseEngine, TrackInfo


def create_engine(preference: str = "auto"):
    """Return (engine, error_message).

    preference: "auto" tries libmpv first then falls back to Qt;
    "mpv" insists on libmpv (falls back too, but reports why);
    "qt" forces the QtMultimedia engine.
    """
    error = ""
    if preference != "qt":
        try:
            from .mpv_engine import MpvEngine
            return MpvEngine(), ""
        except Exception as exc:  # ImportError, OSError (no libmpv), ...
            error = f"libmpv engine unavailable ({exc}); using QtMultimedia fallback."
            if preference == "mpv":
                error = (f"libmpv engine requested but unavailable ({exc}); "
                         "using QtMultimedia fallback. See README for libmpv install steps.")
    from .qt_engine import QtEngine
    return QtEngine(), error


__all__ = ["BaseEngine", "TrackInfo", "create_engine"]
