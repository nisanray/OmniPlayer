"""libmpv engine via python-mpv — the full-power backend.

Plays virtually every codec/container, exposes audio/subtitle tracks and
chapters, video adjustment, EQ audio filters, subtitle styling/delay,
deinterlace and frame capture. Requires the libmpv shared library on the
system (see README per-OS install steps); if it is missing, importing
this module raises and the factory falls back to QtMultimedia.

Embedding: mpv renders into a native child window (wid). That is solid
on Windows and Linux/X11; on macOS and Wayland embedding is best-effort
upstream in mpv itself, which the README states honestly.
"""
from __future__ import annotations

import mpv  # raises ImportError/OSError when libmpv is absent
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ..core.equalizer import mpv_af_string
from .base import BaseEngine, ChapterInfo, TrackInfo


class _Bridge(QObject):
    """Marshals mpv's observer thread callbacks onto the Qt GUI thread."""
    position = Signal(float)
    duration = Signal(float)
    state = Signal(str)
    ended = Signal()
    error = Signal(str)


class MpvEngine(BaseEngine):
    name = "mpv"
    display_name = "libmpv"
    supports_video_adjust = True
    supports_equalizer = True
    supports_external_subtitles = True
    supports_subtitle_style = True
    supports_tracks = True
    supports_chapters = True
    supports_audio_delay = True
    supports_deinterlace = True
    max_volume = 150

    def __init__(self):
        super().__init__()
        self._widget = QWidget()
        self._widget.setObjectName("videoArea")
        self._widget.setStyleSheet("background: #000000;")
        self._player = None
        self._pending_source = ""
        self._pending_autoplay = True
        self._bridge = _Bridge()
        self._bridge.position.connect(lambda s: self._emit_position(s))
        self._bridge.duration.connect(lambda s: self._emit_duration(s))
        self._bridge.state.connect(lambda s: self._emit_state(s))
        self._bridge.ended.connect(lambda: self.on_end())
        self._bridge.error.connect(lambda m: self.on_error(m))

    # ------------------------------------------------------------------
    def widget(self) -> QWidget:
        return self._widget

    def attach(self) -> None:
        """Create the mpv instance once the widget has a native window."""
        self._ensure_player()

    def _ensure_player(self):
        if self._player is not None:
            return self._player
        wid = int(self._widget.winId())
        player = mpv.MPV(
            wid=wid,
            input_default_bindings=False,
            input_vo_keyboard=False,
            osc=False,
            keep_open="yes",
            idle="yes",
            ytdl=True,
            # OmniPlayer manages sidecar subtitle auto-loading itself;
            # mpv's own sub-auto would load the same file a second time.
            sub_auto="no",
        )
        self._player = player

        @player.property_observer("time-pos")
        def _pos(_name, value):
            if value is not None:
                self._bridge.position.emit(float(value))

        @player.property_observer("duration")
        def _dur(_name, value):
            if value is not None:
                self._bridge.duration.emit(float(value))

        @player.property_observer("pause")
        def _pause(_name, value):
            self._bridge.state.emit("paused" if value else "playing")

        @player.event_callback("end-file")
        def _end(event):
            try:
                reason = event.as_dict().get("reason", b"")
                if isinstance(reason, bytes):
                    reason = reason.decode("utf-8", "replace")
            except Exception:
                reason = ""
            if reason == "eof":
                self._bridge.state.emit("stopped")
                self._bridge.ended.emit()
            elif reason == "error":
                self._bridge.error.emit("Playback error (libmpv engine)")

        if self._pending_source:
            source, autoplay = self._pending_source, self._pending_autoplay
            self._pending_source = ""
            self.load(source, autoplay)
        return player

    # ------------------------------------------------------------------
    def load(self, source: str, autoplay: bool = True) -> None:
        self._source = source
        self._emit_position(0.0)
        self._emit_duration(0.0)
        if self._player is None and not self._widget.isVisible():
            self._pending_source, self._pending_autoplay = source, autoplay
            return
        player = self._ensure_player()
        player.pause = not autoplay
        player.play(source)
        self._emit_state("playing" if autoplay else "paused")

    def play(self) -> None:
        self._ensure_player().pause = False

    def pause(self) -> None:
        if self._player is not None:
            self._player.pause = True

    def stop(self) -> None:
        if self._player is not None:
            self._player.command("stop")
        self._emit_position(0.0)
        self._emit_state("stopped")

    def seek(self, seconds: float) -> None:
        player = self._ensure_player()
        player.seek(max(0.0, float(seconds)), reference="absolute", precision="exact")
        self._emit_position(seconds)

    def set_volume(self, volume: int) -> None:
        self._ensure_player().volume = max(0, min(150, int(volume)))

    def set_muted(self, muted: bool) -> None:
        self._ensure_player().mute = bool(muted)

    def set_speed(self, speed: float) -> None:
        self._ensure_player().speed = max(0.1, min(4.0, float(speed)))

    # ------------------------------------------------------------------
    def screenshot(self, path: str) -> bool:
        try:
            self._ensure_player().command("screenshot-to-file", path, "video")
            return True
        except Exception:
            return False

    def set_video_adjust(self, values: dict) -> bool:
        try:
            player = self._ensure_player()
            for prop in ("brightness", "contrast", "saturation", "hue", "gamma"):
                if prop in values:
                    setattr(player, prop, max(-100, min(100, int(values[prop]))))
            sharpness = float(values.get("sharpness", 0) or 0)
            if sharpness > 0:
                amount = sharpness / 100.0 * 1.5
                player.vf = f"unsharp=5:5:{amount:.2f}:5:5:0.0"
            else:
                player.vf = ""
            return True
        except Exception:
            return False

    def set_aspect_ratio(self, ratio: str) -> bool:
        try:
            player = self._ensure_player()
            if ratio == "auto":
                player.video_aspect_override = "-1"
            elif ratio in ("16:9", "4:3", "21:9", "1:1", "16:10", "2.35:1"):
                player.video_aspect_override = ratio
            else:
                return False  # "stretch" has no honest mpv equivalent here
            return True
        except Exception:
            return False

    def set_deinterlace(self, enabled: bool) -> bool:
        try:
            self._ensure_player().deinterlace = "yes" if enabled else "no"
            return True
        except Exception:
            return False

    def set_equalizer(self, bands, enabled: bool, normalize: bool = False) -> bool:
        try:
            chain = mpv_af_string(bands if enabled else [], normalize=normalize)
            self._ensure_player().af = chain
            return True
        except Exception:
            return False

    def load_subtitle(self, path: str) -> bool:
        try:
            self._ensure_player().command("sub-add", path, "select")
            return True
        except Exception:
            return False

    def set_subtitle_delay(self, seconds: float) -> bool:
        try:
            self._ensure_player().sub_delay = float(seconds)
            return True
        except Exception:
            return False

    def set_subtitle_style(self, size: int, color: str, position: int,
                           enabled: bool = True) -> bool:
        try:
            player = self._ensure_player()
            player.sub_visibility = bool(enabled)
            player.sub_font_size = max(10, min(120, int(size)))
            if color:
                player.sub_color = color
            player.sub_pos = max(0, min(100, int(position)))
            return True
        except Exception:
            return False

    def set_audio_delay(self, seconds: float) -> bool:
        try:
            self._ensure_player().audio_delay = float(seconds)
            return True
        except Exception:
            return False

    def tracks(self) -> list[TrackInfo]:
        if self._player is None:
            return []
        result: list[TrackInfo] = []
        try:
            for track in self._player.track_list or []:
                kind = track.get("type", "")
                if kind not in ("audio", "sub", "video"):
                    continue
                title = track.get("title") or ""
                language = track.get("lang") or ""
                codec = track.get("codec") or ""
                label = title or language or codec or f"{kind} {track.get('id')}"
                if codec and codec not in label:
                    label = f"{label} ({codec})"
                result.append(TrackInfo(
                    id=track.get("id"),
                    kind="subtitle" if kind == "sub" else kind,
                    title=label, language=language,
                    selected=bool(track.get("selected")),
                ))
        except Exception:
            return []
        return result

    def select_track(self, track: TrackInfo) -> bool:
        try:
            player = self._ensure_player()
            if track.kind == "audio":
                player.aid = track.id
            elif track.kind == "subtitle":
                player.sid = track.id
            elif track.kind == "video":
                player.vid = track.id
            else:
                return False
            return True
        except Exception:
            return False

    def disable_subtitles(self) -> bool:
        try:
            self._ensure_player().sid = "no"
            return True
        except Exception:
            return False

    def chapters(self) -> list[ChapterInfo]:
        if self._player is None:
            return []
        try:
            return [ChapterInfo(index=i, title=ch.get("title") or f"Chapter {i + 1}",
                                time=float(ch.get("time", 0.0)))
                    for i, ch in enumerate(self._player.chapter_list or [])]
        except Exception:
            return []

    def seek_chapter(self, index: int) -> bool:
        try:
            self._ensure_player().chapter = int(index)
            return True
        except Exception:
            return False

    def shutdown(self) -> None:
        if self._player is not None:
            try:
                self._player.terminate()
            except Exception:
                pass
            self._player = None
