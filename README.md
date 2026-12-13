# OmniPlayer

**Open-source, highly customizable media player for Windows, macOS and Linux** —
an independent alternative in the spirit of PotPlayer: fast, keyboard-driven,
skinnable, with a playlist dock, deep preferences and remappable everything.

> OmniPlayer is original code. It is **not affiliated with PotPlayer/Kakao**
> and contains none of its code, skins, name or assets. It clones the
> *feature set and workflow*, not the proprietary implementation.

![status](https://img.shields.io/badge/status-Phase%201%20(alpha)-orange)
![license](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)
![platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

## Quick start

Requires **Python 3.11+**.

### Windows
```bat
git clone https://github.com/nisanray/OmniPlayer
cd OmniPlayer
run.bat
```
`run.bat` creates a `.venv`, installs dependencies and launches the player.
You can also double-click it. Pass files to open them immediately:
`run.bat "D:\Movies\movie.mkv"`.

### macOS / Linux
```bash
git clone https://github.com/nisanray/OmniPlayer
cd OmniPlayer
./run.sh            # or: bash run.sh
```

### Manual install (any OS)
```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt   # Windows: .venv\Scripts\python
.venv/bin/python -m omniplayer [files...]
```

## Two engines: it runs everywhere, and gets stronger with libmpv

OmniPlayer has a playback-engine abstraction with two backends:

| | **QtMultimedia** (fallback, always available) | **libmpv** (full engine) |
|---|---|---|
| Install | nothing extra — ships with PySide6 | install libmpv (below) |
| Codecs | whatever the OS media stack supports | virtually everything (mkv/hevc/av1/…) |
| External subtitles, styling, delay | ✗ (stored, labelled) | ✓ |
| Video adjustment, deinterlace | ✗ (stored, labelled) | ✓ |
| 10-band equalizer | ✗ (stored, labelled) | ✓ |
| Audio/subtitle tracks, chapters | partial (embedded, if Qt exposes) | ✓ |
| Exact aspect ratios | auto/stretch only | ✓ |
| Frame capture | current video frame | exact decoded frame |

Features the active engine cannot do are **disabled or labelled**, never
faked; your settings are stored and apply automatically once libmpv is
active. The status bar always shows which engine is running. Force an
engine in *Preferences → General* (`auto` / `mpv` / `qt`).

### Installing libmpv (full engine)

- **Windows:** download an mpv Windows build that includes the shared
  library (`mpv-dev` / `libmpv-2.dll`) from the mpv Windows builds
  (shinchiro / zhongfly builds linked from mpv.io), extract it, and put
  `libmpv-2.dll` either next to `python.exe` in `.venv\Scripts\` or in a
  folder on your `PATH`. Then restart OmniPlayer — the status bar should
  say **libmpv**.
- **macOS:** `brew install mpv` (provides `libmpv.dylib`).
- **Linux:** `sudo apt install libmpv-dev mpv` (Debian/Ubuntu) or
  `sudo dnf install mpv-libs` (Fedora) / `sudo pacman -S mpv` (Arch).

The `python-mpv` binding is already in `requirements.txt`; it activates
only when the libmpv shared library is present.

## Features (Phase 1)

**Playback**
- Open files, folders (optional recursive scan) and URLs; drag & drop
- Recent files menu; **resume playback position** per file
- Play/pause/stop, click-to-seek bar with time labels, volume/mute
  (mouse wheel over video), playback speed 0.25×–3×
- Fullscreen (double-click video / `F`), always-on-top, **mini mode**
- **A-B repeat**, per-file **bookmarks** (persisted), go-to-time
- Frame capture to a configurable folder (png/jpg)

**Playlist**
- Dockable playlist: add/remove/clear, double-click to play,
  next/previous, **shuffle**, **repeat off/all/one**
- Save/load **.m3u / .m3u8** playlists

**Video / Audio / Subtitles**
- Brightness/contrast/saturation/hue/gamma/sharpness dialog (libmpv)
- Aspect ratio control, deinterlace (libmpv)
- 10-band **equalizer** with presets + loudness normalization (libmpv)
- Load external subtitles, auto-load sidecar `.srt/.ass` next to the
  video, subtitle delay, font size/color/position (libmpv)
- Audio/subtitle **track selection** and **chapter** menus

**Customization (the point of OmniPlayer)**
- **Skin engine**: skins are editable JSON files in [`skins/`](skins/)
  (Midnight dark, Daylight light, Neon Pop). Copy one, change colors,
  drop it in `skins/` or `<config dir>/skins/`, pick it in Preferences
- Custom accent color, window opacity, UI font size
- **Fully remappable hotkeys** with an editor dialog and conflict
  detection (PotPlayer-style defaults: `Space`, arrows, `F`, `M`, …)
- Customizable toolbar (which buttons, top/bottom, show/hide)
- Multi-page **Preferences** (General, Playback, Video, Audio,
  Subtitles, Playlist, Hotkeys, Skins), persisted as JSON in your user
  config dir (`%APPDATA%\OmniPlayer`, `~/Library/Application Support/OmniPlayer`,
  or `~/.config/OmniPlayer`)
- **Frameless window** toggle with custom draggable title bar
- Remembers window size/position, volume, speed, playlist state

**Menus**: Open · Playback · Video · Audio · Subtitles · Playlist ·
Tools · Help, plus a PotPlayer-style right-click menu on the video.

## PotPlayer parity (honest)

| Area | Status |
|---|---|
| Core playback, playlist, hotkeys, skins, preferences | ✅ Done (Phase 1) |
| Subtitles/tracks/chapters/EQ/video filters | ✅ with libmpv, ⚠ stored-only on Qt fallback |
| Screenshot, A-B repeat, bookmarks, mini mode, frameless | ✅ Done |
| Zoom/pan, crop, rotate, frame-step | 🔜 Planned |
| Playlist search/sort, file association, tray icon | 🔜 Planned |
| Skin layout editor (move UI elements), plugins | 🔜 Planned |
| Capture devices, TV tuner, 3D, broadcasting | ❌ Not planned |

Full checklist: [docs/FEATURES.md](docs/FEATURES.md).

## Roadmap

- **Phase 2:** zoom/pan/crop/rotate, frame-step, playlist search & sort,
  audio normalization controls in UI, subtitle search/download hooks,
  file-association helper, system tray, more skins.
- **Phase 3:** plugin API (Python), skin layout customization, bundled
  libmpv in packaged builds, auto-update check, translations.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest tests -q        # core logic tests (headless, no Qt)
python -m compileall omniplayer tests
```

Architecture: `omniplayer/core/` is pure Python (config, playlist/M3U,
hotkeys, themes, bookmarks, equalizer, time formatting — **no Qt
imports**, fully unit-tested). `omniplayer/engines/` holds the libmpv and
QtMultimedia backends behind one interface. `omniplayer/ui/` is PySide6.

Packaged builds: the GitHub Actions workflow builds Windows/macOS/Linux
PyInstaller binaries **only** on manual dispatch or version tags (`v*`) —
never on ordinary pushes.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE). PySide6/Qt and libmpv keep
their own (L)GPL licenses.
