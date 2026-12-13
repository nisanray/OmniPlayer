# OmniPlayer

Open-source, highly customizable, cross-platform media player — a
PotPlayer-style alternative written in **pure Rust** (single binary, no
webview, no Python): [egui](https://github.com/emilk/egui) via eframe
(glow/OpenGL) for the UI and [libmpv](https://mpv.io) for playback, rendered
through mpv's OpenGL render API into the same window on Windows, macOS and
Linux.

Original code only: OmniPlayer clones PotPlayer's *feature set and workflow*,
never its proprietary code, skins or assets.

> The first prototype was Python + PySide6. It is preserved, unmaintained,
> under [`legacy/python/`](legacy/python/). The Rust build in this repo root
> is the real OmniPlayer.

## Screenshots

![OmniPlayer main window playing video with playlist](docs/screenshots/main-window.png)

| Neon Pop skin | Preferences | Equalizer |
|---|---|---|
| ![Neon Pop skin](docs/screenshots/neon-skin.png) | ![Preferences](docs/screenshots/preferences.png) | ![Equalizer](docs/screenshots/equalizer.png) |

## Features

- **Playback:** open files / folder / URL (yt-dlp supported by mpv), drag &
  drop, recent files, per-file resume position, seek bar, volume/mute
  (wheel over video), speed 0.25x-3x, fullscreen, always-on-top, mini mode
- **Playlist:** panel with add/remove/clear, double-click to play,
  next/previous, shuffle, repeat off/all/one, save/load `.m3u`/`.m3u8`
- **PotPlayer-style controls:** menu bar (Open, Playback, Video, Audio,
  Subtitles, Playlist, Tools, Help), right-click context menu on the video,
  click to pause, double-click for fullscreen
- **Tools:** A-B repeat, per-file bookmarks, go-to-time, frame capture
  (PNG) to a configurable folder
- **Video:** brightness/contrast/saturation/hue/gamma/sharpness, aspect
  ratio (auto/16:9/4:3/21:9/1:1/stretch), deinterlace, chapter menu
- **Audio:** 10-band equalizer with 10 presets + loudness normalization,
  audio track selection, audio delay
- **Subtitles:** external subtitle load (+ sidecar auto-load by mpv),
  track selection incl. Off, delay, font size/color/position
- **Highly customizable:**
  - JSON skin engine — 3 bundled skins ([`skins/`](skins/): Midnight,
    Daylight, Neon Pop) plus your own from the config dir
  - Accent color override, UI opacity, UI font size
  - **32 remappable hotkeys** with an editor dialog and conflict detection
  - 8-section Preferences, JSON config in the OS config dir
  - Window size/position memory, toolbar/status-bar/playlist toggles

See [`docs/FEATURES.md`](docs/FEATURES.md) for the honest parity checklist
(done / partial / planned).

## Building

Prerequisites on every OS:

1. **Rust stable** via [rustup](https://rustup.rs)
2. **libmpv** (mpv >= 0.35, client API 2.x) — see per-OS notes below

Then:

```sh
cargo run --release            # build + run
cargo build --release          # binary at target/release/omniplayer
cargo test                     # core unit tests
./target/release/omniplayer --help
```

### Linux

```sh
sudo apt install libmpv-dev        # Debian/Ubuntu
# Fedora: sudo dnf install mpv-libs-devel
# Arch:   sudo pacman -S mpv
cargo run --release
```

### macOS

```sh
brew install mpv                   # provides libmpv
cargo run --release
```

If the linker cannot find libmpv, add Homebrew's lib dir:
`RUSTFLAGS="-L /opt/homebrew/lib" cargo run --release`
(Apple Silicon) or `-L /usr/local/lib` (Intel).

### Windows

Windows is the fiddly one because libmpv ships as a DLL plus an import
library, and the `libmpv2` crate links against it via its `build_libmpv`
feature + the `MPV_SOURCE` environment variable:

1. Install Rust (MSVC toolchain) via rustup, plus the Visual Studio
   Build Tools ("Desktop development with C++").
2. Download a 64-bit mpv **dev** build — the `mpv-dev-x86_64-*.7z`
   archive from the shinchiro builds linked at
   [mpv.io/installation](https://mpv.io/installation/) (zhongfly builds
   also work). It contains `libmpv-2.dll`, `libmpv.dll.a` and
   `include/mpv/*.h`.
3. Create a folder layout the crate expects — `MPV_SOURCE` pointing at a
   directory containing a `64` subfolder with the dev build contents:

   ```text
   C:\mpv-dev\
     64\
       libmpv-2.dll
       libmpv.dll.a
       include\mpv\client.h ...
   ```

4. Build with the feature and the env var (PowerShell):

   ```powershell
   $env:MPV_SOURCE = "C:\mpv-dev"
   cargo run --release --features build_libmpv
   ```

5. At **runtime**, `libmpv-2.dll` must be findable: copy it next to
   `omniplayer.exe` (simplest) or add its folder to `PATH`.

> Honest status: developed and runtime-verified on Linux; Windows and
> macOS compile in CI and ship in GitHub Releases (v0.2.0+), but have not
> yet been run on real Windows/macOS machines — reports welcome.
>
> Easiest install: grab the archive for your OS from
> [Releases](https://github.com/nisanray/OmniPlayer/releases) — the Windows
> zip includes `libmpv-2.dll`; macOS/Linux need system libmpv (above).

## Configuration

- Config file: `<OS config dir>/omniplayer/config.json`
  (Windows: `%APPDATA%\nisanray\OmniPlayer\config\config.json`,
  macOS: `~/Library/Application Support/dev.nisanray.OmniPlayer/`,
  Linux: `~/.config/omniplayer/`)
- Your skins: `<OS config dir>/omniplayer/skins/*.json` — copy one from
  [`skins/`](skins/), change the colors, restart. Same `id` overrides a
  bundled skin.

## Project layout

```text
Cargo.toml                  workspace
crates/omniplayer-core/     pure logic: config, playlist/M3U, hotkeys,
                            skins, bookmarks, EQ, time formatting (+ tests)
crates/omniplayer/          the app: egui UI + libmpv engine/rendering
crates/libmpv2/             vendored libmpv2 with FBO internal_format fix
docs/screenshots/           real screenshots of the running app
skins/                      bundled JSON skins (embedded in the binary)
docs/FEATURES.md            PotPlayer-parity checklist
legacy/python/              the retired Python/PySide6 prototype
.github/workflows/build.yml cross-platform release builds
                            (manual / version tags only, never on push)
```

## License

GPL-3.0-or-later — see [LICENSE](LICENSE). libmpv and the libmpv2 crates
are LGPL-2.1; egui/eframe/glow are MIT OR Apache-2.0.
