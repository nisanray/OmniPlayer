# OmniPlayer feature / PotPlayer-parity checklist

Legend: ✅ done · ⚠ partial · 🔜 planned · ❌ not planned.
This checklist describes the **Rust build** (repo root). The Python
prototype under `legacy/python/` is frozen.

## Playback
- [x] ✅ Open files / folder / URL, drag & drop, command-line files
- [x] ✅ Recent files, resume position per file
- [x] ✅ Play/pause/stop, seek bar, time labels, click-to-pause video
- [x] ✅ Volume/mute, wheel-over-video volume, speed 0.25x-3x
- [x] ✅ Fullscreen (double-click too), always-on-top, mini mode
- [x] ✅ A-B repeat, bookmarks (persisted per file), go-to-time
- [x] ✅ Frame capture (PNG) to configurable folder
- [ ] 🔜 Frame-step forward/back, playback OSD overlay
- [ ] 🔜 Remember per-file audio/subtitle track choice

## Playlist
- [x] ✅ Panel: add/remove/clear, double-click play, next/previous
- [x] ✅ Shuffle, repeat off/all/one
- [x] ✅ Save/load .m3u/.m3u8 (relative paths resolved)
- [ ] 🔜 Search/filter, sort, drag-to-reorder
- [ ] 🔜 Playlist tabs / multiple playlists

## Video
- [x] ✅ Brightness/contrast/saturation/hue/gamma/sharpness (mpv)
- [x] ✅ Aspect ratio: auto/16:9/4:3/21:9/1:1/stretch
- [x] ✅ Deinterlace, chapters menu
- [x] ✅ Hardware decoding toggle (applies on restart)
- [ ] 🔜 Zoom/pan, crop, rotate/flip
- [ ] 🔜 Video filter presets (denoise etc.), HDR tone-mapping controls

## Audio
- [x] ✅ 10-band equalizer + 10 presets, loudness normalization
- [x] ✅ Audio track selection, audio delay
- [ ] 🔜 Audio device picker, channel mapping, downmix controls

## Subtitles
- [x] ✅ External subtitle load + sidecar auto-load (mpv)
- [x] ✅ Delay +/-, font size/color/position
- [x] ✅ Subtitle track selection incl. Off
- [ ] 🔜 Subtitle search/download, dual subtitles, subtitle editor

## Customization
- [x] ✅ Skin engine: editable JSON skins (3 bundled + user folder)
- [x] ✅ Accent color override, UI opacity, UI font size
- [x] ✅ 32 remappable hotkeys + editor + conflict detection
- [x] ✅ Toolbar/status-bar/playlist toggles, window geometry memory
- [x] ✅ 8-section preferences, JSON config in OS config dir
- [x] ✅ PotPlayer-style menus + right-click context menu
- [ ] 🔜 Frameless window + custom title bar (was in Python prototype)
- [ ] 🔜 Skin layout editor (rearrange UI elements)
- [ ] 🔜 Plugin API, translations

## Platform / packaging
- [x] ✅ Windows/macOS/Linux from one Rust codebase (single binary)
- [x] ✅ libmpv OpenGL render API embedded in the egui window
- [x] ✅ GitHub Actions Rust release builds (manual/tag only) —
      v0.2.0 run green on Windows/macOS/Linux with release assets;
      Windows job fetches an mpv dev build and bundles libmpv-2.dll
- [ ] 🔜 Installers (MSI/DMG/AppImage), bundled libmpv in releases
- [ ] 🔜 File associations, system tray, auto-update check
- [ ] 🔜 Verified runs on real Windows/macOS hardware (CI compile-verified)

## Not planned
- ❌ TV tuner / capture devices, broadcasting, 3D playback
- ❌ Anything copied from PotPlayer (code, skins, assets) — original only
