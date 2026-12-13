"""Media file recognition and folder scanning (no Qt)."""
from __future__ import annotations

import os
from pathlib import Path

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v",
    ".mpg", ".mpeg", ".ts", ".m2ts", ".mts", ".3gp", ".ogv", ".rm",
    ".rmvb", ".vob", ".asf", ".f4v", ".divx", ".xvid",
}
AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma",
    ".ape", ".alac", ".aiff", ".mid", ".midi", ".mka", ".ac3", ".dts",
}
SUBTITLE_EXTENSIONS = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".smi", ".sbv"}
PLAYLIST_EXTENSIONS = {".m3u", ".m3u8", ".pls"}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS

_URL_SCHEMES = ("http://", "https://", "rtsp://", "rtmp://", "ftp://", "udp://", "mms://")


def is_url(value: str) -> bool:
    return isinstance(value, str) and value.lower().startswith(_URL_SCHEMES)


def extension_of(value: str) -> str:
    if is_url(value):
        value = value.split("?", 1)[0].split("#", 1)[0]
    return os.path.splitext(value)[1].lower()


def is_media(value: str) -> bool:
    return is_url(value) or extension_of(value) in MEDIA_EXTENSIONS


def is_subtitle(value: str) -> bool:
    return extension_of(value) in SUBTITLE_EXTENSIONS


def is_playlist(value: str) -> bool:
    return extension_of(value) in PLAYLIST_EXTENSIONS


def display_name(value: str) -> str:
    if is_url(value):
        tail = value.rstrip("/").rsplit("/", 1)[-1].split("?", 1)[0]
        return tail or value
    return Path(value).name or value


def scan_folder(folder: str | Path, recursive: bool = False) -> list[str]:
    """Return sorted media file paths inside *folder*."""
    root = Path(folder)
    if not root.is_dir():
        return []
    walker = root.rglob("*") if recursive else root.iterdir()
    found = [str(p) for p in walker if p.is_file() and is_media(str(p))]
    return sorted(found, key=lambda s: s.lower())


def find_sidecar_subtitles(media_path: str) -> list[str]:
    """Subtitle files next to a media file sharing its stem (movie.srt,
    movie.en.srt, ...)."""
    if is_url(media_path):
        return []
    path = Path(media_path)
    if not path.parent.is_dir():
        return []
    stem = path.stem.lower()
    out = []
    for candidate in sorted(path.parent.iterdir()):
        if not candidate.is_file() or not is_subtitle(str(candidate)):
            continue
        cstem = candidate.stem.lower()
        if cstem == stem or cstem.startswith(stem + "."):
            out.append(str(candidate))
    return out
