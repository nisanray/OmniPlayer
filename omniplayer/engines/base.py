"""Engine interface shared by the libmpv and QtMultimedia backends.

The UI talks only to this interface. Features an engine cannot do return
False / empty lists so the UI can disable or label them honestly instead
of faking them.

Callbacks (assign plain callables):
    on_position(seconds), on_duration(seconds), on_state(state),
    on_end(), on_error(message)
States: "playing", "paused", "stopped", "buffering".
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TrackInfo:
    id: object          # engine-specific identifier
    kind: str           # "audio" | "subtitle" | "video"
    title: str
    language: str = ""
    selected: bool = False


@dataclass
class ChapterInfo:
    index: int
    title: str
    time: float


class BaseEngine:
    name = "base"
    display_name = "Base engine"
    # Capability flags the UI uses to enable/label controls honestly.
    supports_video_adjust = False
    supports_equalizer = False
    supports_external_subtitles = False
    supports_subtitle_style = False
    supports_tracks = False
    supports_chapters = False
    supports_audio_delay = False
    supports_deinterlace = False
    max_volume = 100

    def __init__(self):
        self.on_position = lambda seconds: None
        self.on_duration = lambda seconds: None
        self.on_state = lambda state: None
        self.on_end = lambda: None
        self.on_error = lambda message: None
        self._position = 0.0
        self._duration = 0.0
        self._state = "stopped"
        self._source = ""

    # -- widget ------------------------------------------------------------
    def widget(self):
        raise NotImplementedError

    def attach(self) -> None:
        """Called after the widget is shown (native window exists)."""

    # -- transport ---------------------------------------------------------
    def load(self, source: str, autoplay: bool = True) -> None:
        raise NotImplementedError

    def play(self) -> None:
        raise NotImplementedError

    def pause(self) -> None:
        raise NotImplementedError

    def toggle_pause(self) -> None:
        if self._state == "playing":
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        raise NotImplementedError

    def seek(self, seconds: float) -> None:
        raise NotImplementedError

    def seek_relative(self, delta: float) -> None:
        target = self._position + delta
        if self._duration:
            target = min(target, max(0.0, self._duration - 0.5))
        self.seek(max(0.0, target))

    # -- properties --------------------------------------------------------
    @property
    def position(self) -> float:
        return self._position

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def state(self) -> str:
        return self._state

    @property
    def source(self) -> str:
        return self._source

    @property
    def is_playing(self) -> bool:
        return self._state == "playing"

    def set_volume(self, volume: int) -> None:
        raise NotImplementedError

    def set_muted(self, muted: bool) -> None:
        raise NotImplementedError

    def set_speed(self, speed: float) -> None:
        raise NotImplementedError

    # -- optional features (honest defaults) -------------------------------
    def screenshot(self, path: str) -> bool:
        return False

    def set_video_adjust(self, values: dict) -> bool:
        return False

    def set_aspect_ratio(self, ratio: str) -> bool:
        return False

    def set_deinterlace(self, enabled: bool) -> bool:
        return False

    def set_equalizer(self, bands, enabled: bool, normalize: bool = False) -> bool:
        return False

    def load_subtitle(self, path: str) -> bool:
        return False

    def set_subtitle_delay(self, seconds: float) -> bool:
        return False

    def set_subtitle_style(self, size: int, color: str, position: int,
                           enabled: bool = True) -> bool:
        return False

    def set_audio_delay(self, seconds: float) -> bool:
        return False

    def tracks(self) -> list[TrackInfo]:
        return []

    def select_track(self, track: TrackInfo) -> bool:
        return False

    def chapters(self) -> list[ChapterInfo]:
        return []

    def seek_chapter(self, index: int) -> bool:
        return False

    def shutdown(self) -> None:
        pass

    # -- helpers for subclasses --------------------------------------------
    def _emit_position(self, seconds: float) -> None:
        self._position = max(0.0, float(seconds or 0.0))
        self.on_position(self._position)

    def _emit_duration(self, seconds: float) -> None:
        self._duration = max(0.0, float(seconds or 0.0))
        self.on_duration(self._duration)

    def _emit_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.on_state(state)
