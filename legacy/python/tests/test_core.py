"""Headless unit tests for omniplayer.core (no Qt imports anywhere)."""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from omniplayer.core.bookmarks import Bookmarks
from omniplayer.core.config import Config, deep_merge
from omniplayer.core.equalizer import is_flat, mpv_af_string, sanitize_bands
from omniplayer.core.hotkeys import (
    DEFAULT_HOTKEYS, find_conflicts, merge_hotkeys, normalize_key,
)
from omniplayer.core.media import (
    display_name, find_sidecar_subtitles, is_media, is_playlist,
    is_subtitle, is_url, scan_folder,
)
from omniplayer.core.playlist import Playlist, PlaylistItem, parse_m3u, render_m3u
from omniplayer.core.themes import (
    discover_skins, is_hex_color, render_qss, validate_skin,
)
from omniplayer.core.timefmt import format_time, format_time_ms, parse_time


# -- timefmt ---------------------------------------------------------------
def test_format_time():
    assert format_time(0) == "00:00"
    assert format_time(65) == "01:05"
    assert format_time(3725) == "1:02:05"
    assert format_time(None) == "00:00"
    assert format_time(-5) == "00:00"


def test_format_time_ms_and_parse():
    assert format_time_ms(61.5) == "01:01.500"
    assert parse_time("90") == 90
    assert parse_time("1:30") == 90
    assert parse_time("1:02:03.5") == 3723.5


def test_parse_time_rejects_garbage():
    for bad in ("", "abc", "1:2:3:4", "-5"):
        try:
            parse_time(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"parse_time({bad!r}) should fail")


# -- media -----------------------------------------------------------------
def test_media_recognition():
    assert is_media("movie.mkv") and is_media("song.FLAC")
    assert is_media("https://example.com/stream")
    assert not is_media("notes.txt")
    assert is_subtitle("movie.en.srt") and not is_subtitle("movie.mp4")
    assert is_playlist("list.m3u8")
    assert is_url("rtsp://cam.local/feed") and not is_url("C:/videos/a.mp4")
    assert display_name("/home/user/My Movie.mp4") == "My Movie.mp4"


def test_scan_folder_and_sidecars(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"x")
    (tmp_path / "b.mp3").write_bytes(b"x")
    (tmp_path / "c.txt").write_bytes(b"x")
    (tmp_path / "a.srt").write_bytes(b"x")
    (tmp_path / "a.en.ass").write_bytes(b"x")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "d.mkv").write_bytes(b"x")
    assert [Path(p).name for p in scan_folder(tmp_path)] == ["a.mp4", "b.mp3"]
    assert len(scan_folder(tmp_path, recursive=True)) == 3
    sidecars = [Path(p).name for p in find_sidecar_subtitles(str(tmp_path / "a.mp4"))]
    assert sidecars == ["a.en.ass", "a.srt"]


# -- playlist --------------------------------------------------------------
def make_playlist(n=3):
    playlist = Playlist()
    playlist.add([f"/media/{i}.mp4" for i in range(n)])
    return playlist


def test_playlist_add_remove_current_tracking():
    playlist = make_playlist()
    assert len(playlist) == 3
    playlist.set_current(1)
    playlist.remove(0)
    assert playlist.current_index == 0
    assert playlist.current.path == "/media/1.mp4"
    playlist.remove(0)
    assert playlist.current.path == "/media/2.mp4"
    playlist.clear()
    assert len(playlist) == 0 and playlist.current is None


def test_playlist_dedupe_and_move():
    playlist = make_playlist(2)
    assert playlist.add(["/media/0.mp4", "/media/9.mp4"], dedupe=True) == 1
    playlist.set_current(2)
    assert playlist.move(2, 0)
    assert playlist.current_index == 0
    assert playlist.items[0].path == "/media/9.mp4"


def test_playlist_next_previous_repeat():
    playlist = make_playlist()
    playlist.set_current(2)
    assert playlist.next_index() == -1                 # repeat off: stop
    playlist.set_repeat_mode("all")
    assert playlist.next_index() == 0                  # wraps
    playlist.set_repeat_mode("one")
    assert playlist.next_index(auto=True) == 2         # auto: replay
    assert playlist.next_index(auto=False) == -1       # manual Next still moves on
    playlist.set_current(0)
    assert playlist.previous_index() == -1
    playlist.set_repeat_mode("all")
    assert playlist.previous_index() == 2
    assert playlist.cycle_repeat() == "one"


def test_playlist_shuffle_never_repeats_current():
    playlist = make_playlist(5)
    playlist.shuffle = True
    playlist._rng = random.Random(42)
    playlist.set_current(2)
    for _ in range(50):
        assert playlist.next_index() != 2


def test_m3u_round_trip(tmp_path):
    items = [PlaylistItem("/media/a.mp4", "Movie A", 3661),
             PlaylistItem("https://example.com/live", "Live", 0)]
    text = render_m3u(items)
    assert text.startswith("#EXTM3U")
    parsed = parse_m3u(text)
    assert [i.path for i in parsed] == [i.path for i in items]
    assert parsed[0].title == "Movie A" and parsed[0].duration == 3661


def test_m3u_relative_paths(tmp_path):
    parsed = parse_m3u("#EXTM3U\nsub/movie.mp4\n", base_dir=tmp_path)
    assert parsed[0].path == str(tmp_path / "sub" / "movie.mp4")


# -- config ----------------------------------------------------------------
def test_config_defaults_merge_and_dotted_access(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"playback": {"volume": 33}, "custom": 1}))
    config = Config(path)
    assert config.get("playback.volume") == 33
    assert config.get("playback.speed") == 1.0        # default survived merge
    assert config.get("custom") == 1                  # unknown keys preserved
    config.set("appearance.skin", "neon")
    assert config.save()
    assert Config(path).get("appearance.skin") == "neon"


def test_config_corrupt_file_falls_back(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json")
    assert Config(path).get("playback.volume") == 80


def test_deep_merge_does_not_mutate():
    base = {"a": {"b": 1}}
    merged = deep_merge(base, {"a": {"c": 2}})
    assert base == {"a": {"b": 1}} and merged == {"a": {"b": 1, "c": 2}}


def test_recent_and_resume(tmp_path):
    config = Config(tmp_path / "config.json")
    config.set("general.recent_limit", 2)
    for name in ("a.mp4", "b.mp4", "a.mp4", "c.mp4"):
        config.add_recent(name)
    assert config.data["recent_files"] == ["c.mp4", "a.mp4"]
    config.set_resume("a.mp4", 120, duration=600)
    assert config.get_resume("a.mp4") == 120
    config.set_resume("a.mp4", 595, duration=600)     # finished -> cleared
    assert config.get_resume("a.mp4") == 0
    config.set_resume("a.mp4", 2, duration=600)       # barely started
    assert config.get_resume("a.mp4") == 0


# -- hotkeys ---------------------------------------------------------------
def test_hotkey_normalize_and_conflicts():
    assert normalize_key("ctrl + o") == "Ctrl+O"
    assert normalize_key("Shift+Ctrl+o") == "Ctrl+Shift+O"
    assert normalize_key("") == ""
    assert find_conflicts(DEFAULT_HOTKEYS) == {}
    conflicts = find_conflicts({"a": "Ctrl+O", "b": "ctrl+o", "c": "Space"})
    assert conflicts == {"Ctrl+O": ["a", "b"]}


def test_hotkey_merge_drops_unknown():
    merged = merge_hotkeys({"play_pause": "k", "bogus": "Ctrl+Z"})
    assert merged["play_pause"] == "K"
    assert "bogus" not in merged
    assert merged["stop"] == DEFAULT_HOTKEYS["stop"]


# -- bookmarks -------------------------------------------------------------
def test_bookmarks_crud():
    store = {}
    bookmarks = Bookmarks(store)
    bookmarks.add("/m.mp4", 90)
    bookmarks.add("/m.mp4", 30, "Intro end")
    bookmarks.add("/m.mp4", 90.2)                     # replaces near-duplicate
    entries = bookmarks.list("/m.mp4")
    assert [e["time"] for e in entries] == [30, 90.2]
    assert entries[0]["label"] == "Intro end"
    assert bookmarks.next_after("/m.mp4", 40)["time"] == 90.2
    assert bookmarks.previous_before("/m.mp4", 40)["time"] == 30
    assert bookmarks.delete("/m.mp4", 30)
    assert not bookmarks.delete("/m.mp4", 12345)
    bookmarks.clear("/m.mp4")
    assert bookmarks.list("/m.mp4") == [] and "/m.mp4" not in store


# -- themes ----------------------------------------------------------------
def test_skin_validation_and_qss():
    skin = validate_skin({"name": "Mine", "colors": {"accent": "#ff0000",
                                                     "text": "not-a-color"}})
    assert skin["name"] == "Mine"
    assert skin["colors"]["accent"] == "#ff0000"
    assert skin["colors"]["text"] == "#e8ecf3"        # invalid -> default
    qss = render_qss(skin, accent_override="#00ff00", font_size=15)
    assert "#00ff00" in qss and "15px" in qss
    assert is_hex_color("#abc") and not is_hex_color("red")


def test_bundled_skins_discoverable():
    skins_dir = Path(__file__).resolve().parents[1] / "skins"
    skins = discover_skins(skins_dir)
    assert {"midnight", "daylight", "neon"} <= set(skins)
    for skin in skins.values():
        assert render_qss(skin)                       # renders without error


# -- equalizer -------------------------------------------------------------
def test_equalizer():
    assert sanitize_bands([99, -99])[:2] == [12.0, -12.0]
    assert len(sanitize_bands(None)) == 10
    assert is_flat([0] * 10) and not is_flat([1] + [0] * 9)
    assert mpv_af_string([0] * 10) == ""
    chain = mpv_af_string([6, 0, 0, 0, 0, 0, 0, 0, 0, -3])
    assert "equalizer=f=31" in chain and "g=6.0" in chain
    assert "equalizer=f=16000" in chain
    assert mpv_af_string([0] * 10, normalize=True) == "loudnorm"
