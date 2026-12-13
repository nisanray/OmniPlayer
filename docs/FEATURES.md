# OmniPlayer feature / PotPlayer-parity checklist

Legend: ✅ done · ⚠ partial (engine-dependent or limited) · 🔜 planned ·
❌ not planned. "libmpv" = full with libmpv engine, stored/labelled on the
QtMultimedia fallback (never faked).

## Playback
- [x] ✅ Open files / folder / URL, drag & drop
- [x] ✅ Recent files, resume position per file
- [x] ✅ Play/pause/stop, seek bar (click-to-jump), time labels
- [x] ✅ Volume/mute, wheel-over-video volume, speed 0.25×–3×
- [x] ✅ Fullscreen, always-on-top, mini mode
- [x] ✅ A-B repeat, bookmarks (persisted per file), go-to-time
- [x] ✅ Frame capture to configurable folder
- [ ] 🔜 Frame-step forward/back, playback position OSD
- [ ] 🔜 Remember per-file audio/subtitle track choice

## Playlist
- [x] ✅ Dock: add/remove/clear, double-click play, next/previous
- [x] ✅ Shuffle, repeat off/all/one
- [x] ✅ Save/load .m3u/.m3u8
- [ ] 🔜 Search/filter, sort, drag-to-reorder
- [ ] 🔜 Playlist tabs / multiple playlists

## Video
- [x] ⚠ Brightness/contrast/saturation/hue/gamma/sharpness (libmpv)
- [x] ⚠ Aspect ratio: exact ratios (libmpv); auto/stretch (Qt)
- [x] ⚠ Deinterlace (libmpv)
- [x] ⚠ Chapters menu (libmpv)
- [ ] 🔜 Zoom/pan, crop, rotate/flip
- [ ] 🔜 Video filters (denoise, sharpen presets), HDR tone-mapping controls

## Audio
- [x] ⚠ 10-band equalizer + presets (libmpv)
- [x] ⚠ Loudness normalization (libmpv)
- [x] ⚠ Audio track selection (libmpv full; Qt embedded if exposed)
- [x] ⚠ Audio delay (libmpv)
- [ ] 🔜 Audio device picker, channel mapping, downmix controls

## Subtitles
- [x] ⚠ External subtitle load + sidecar auto-load (libmpv)
- [x] ⚠ Delay +/-, font size/color/position (libmpv)
- [x] ⚠ Subtitle track selection incl. Off (libmpv)
- [ ] 🔜 Subtitle search/download, dual subtitles, subtitle editor

## Customization
- [x] ✅ Skin engine: editable JSON skins (3 bundled), user skins folder
- [x] ✅ Accent color override, window opacity, UI font size
- [x] ✅ Fully remappable hotkeys + editor + conflict detection
- [x] ✅ Toolbar buttons/position/visibility, status bar toggle
- [x] ✅ Multi-page preferences, JSON config in user config dir
- [x] ✅ Frameless window + custom title bar, window geometry memory
- [x] ✅ PotPlayer-style menus + right-click context menu
- [ ] 🔜 Skin layout editor (rearrange UI elements)
- [ ] 🔜 Plugin API (Python), translations

## Platform / packaging
- [x] ✅ Windows/macOS/Linux from one codebase (Python + PySide6)
- [x] ✅ run.bat / run.sh launchers (venv + deps + launch)
- [x] ✅ GitHub Actions PyInstaller builds (manual/tag only)
- [ ] 🔜 Bundled libmpv in packaged builds, installers (MSI/DMG/AppImage)
- [ ] 🔜 File associations, system tray, auto-update check

## Not planned
- ❌ TV tuner / capture devices, broadcasting, 3D playback
- ❌ Anything copied from PotPlayer (code, skins, assets) — original only
