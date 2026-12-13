"""QtMultimedia fallback engine — runs everywhere PySide6 runs.

Codec coverage depends on the OS media stack (Windows Media Foundation,
AVFoundation on macOS, GStreamer/FFmpeg backend on Linux), so it plays
common formats out of the box but cannot match libmpv. Video adjustment,
EQ, external subtitles and delays are NOT supported here and report
False so the UI labels them "needs libmpv engine" instead of faking.
"""
from __future__ import annotations

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QWidget

from ..core.media import is_url
from .base import BaseEngine, ChapterInfo, TrackInfo


class QtEngine(BaseEngine):
    name = "qt"
    display_name = "QtMultimedia (fallback)"
    supports_tracks = True  # embedded audio/subtitle tracks, when exposed by Qt
    max_volume = 100

    def __init__(self):
        super().__init__()
        self._widget = QVideoWidget()
        self._widget.setObjectName("videoArea")
        self._player = QMediaPlayer()
        self._audio = QAudioOutput()
        self._player.setAudioOutput(self._audio)
        self._player.setVideoOutput(self._widget)
        # Tap the widget's video sink so we can grab frames for screenshots.
        self._last_frame = None
        try:
            self._widget.videoSink().videoFrameChanged.connect(self._on_frame)
        except Exception:
            pass

        self._player.positionChanged.connect(
            lambda ms: self._emit_position(ms / 1000.0))
        self._player.durationChanged.connect(
            lambda ms: self._emit_duration(ms / 1000.0))
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(
            lambda _err, msg: self.on_error(msg or "Playback error (Qt engine)"))

    # ------------------------------------------------------------------
    def widget(self) -> QWidget:
        return self._widget

    def load(self, source: str, autoplay: bool = True) -> None:
        self._source = source
        self._emit_position(0.0)
        self._emit_duration(0.0)
        url = QUrl(source) if is_url(source) else QUrl.fromLocalFile(source)
        self._player.setSource(url)
        if autoplay:
            self._player.play()

    def play(self) -> None:
        self._player.play()

    def pause(self) -> None:
        self._player.pause()

    def stop(self) -> None:
        self._player.stop()
        self._emit_position(0.0)
        self._emit_state("stopped")

    def seek(self, seconds: float) -> None:
        self._player.setPosition(int(max(0.0, seconds) * 1000))
        self._emit_position(seconds)

    def set_volume(self, volume: int) -> None:
        self._audio.setVolume(max(0, min(100, volume)) / 100.0)

    def set_muted(self, muted: bool) -> None:
        self._audio.setMuted(bool(muted))

    def set_speed(self, speed: float) -> None:
        self._player.setPlaybackRate(max(0.1, min(4.0, float(speed))))

    # ------------------------------------------------------------------
    def screenshot(self, path: str) -> bool:
        frame = self._last_frame
        if frame is None or not frame.isValid():
            return False
        image: QImage = frame.toImage()
        if image.isNull():
            return False
        return bool(image.save(path))

    def set_aspect_ratio(self, ratio: str) -> bool:
        # QVideoWidget can keep or ignore the native aspect; exact ratios
        # need libmpv. "stretch" maps to IgnoreAspectRatio honestly.
        if ratio == "stretch":
            self._widget.setAspectRatioMode(Qt.AspectRatioMode.IgnoreAspectRatio)
            return True
        if ratio == "auto":
            self._widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            return True
        return False

    def tracks(self) -> list[TrackInfo]:
        result: list[TrackInfo] = []
        try:
            for i, track in enumerate(self._player.audioTracks()):
                result.append(TrackInfo(
                    id=("audio", i), kind="audio",
                    title=_track_title(track, f"Audio {i + 1}"),
                    selected=(i == self._player.activeAudioTrack())))
            for i, track in enumerate(self._player.subtitleTracks()):
                result.append(TrackInfo(
                    id=("subtitle", i), kind="subtitle",
                    title=_track_title(track, f"Subtitle {i + 1}"),
                    selected=(i == self._player.activeSubtitleTrack())))
        except Exception:
            return []
        return result

    def select_track(self, track: TrackInfo) -> bool:
        try:
            kind, index = track.id
            if kind == "audio":
                self._player.setActiveAudioTrack(index)
            elif kind == "subtitle":
                self._player.setActiveSubtitleTrack(index)
            else:
                return False
            return True
        except Exception:
            return False

    def chapters(self) -> list[ChapterInfo]:
        return []  # QtMultimedia does not expose chapters reliably.

    def shutdown(self) -> None:
        self._player.stop()

    # ------------------------------------------------------------------
    def _on_frame(self, frame) -> None:
        if frame is not None and frame.isValid():
            self._last_frame = frame

    def _on_state(self, state) -> None:
        mapping = {
            QMediaPlayer.PlaybackState.PlayingState: "playing",
            QMediaPlayer.PlaybackState.PausedState: "paused",
            QMediaPlayer.PlaybackState.StoppedState: "stopped",
        }
        self._emit_state(mapping.get(state, "stopped"))

    def _on_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._emit_state("stopped")
            self.on_end()
        elif status in (QMediaPlayer.MediaStatus.LoadingMedia,
                        QMediaPlayer.MediaStatus.BufferingMedia,
                        QMediaPlayer.MediaStatus.StalledMedia):
            self.on_state("buffering")


def _track_title(track, fallback: str) -> str:
    try:
        from PySide6.QtMultimedia import QMediaMetaData
        title = track.metaData().stringValue(QMediaMetaData.Key.Title)
        language = track.metaData().stringValue(QMediaMetaData.Key.Language)
        parts = [p for p in (title, language) if p]
        return " — ".join(parts) if parts else fallback
    except Exception:
        return fallback
