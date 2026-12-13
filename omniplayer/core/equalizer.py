"""10-band equalizer model + mpv audio-filter rendering (no Qt)."""
from __future__ import annotations

BAND_FREQUENCIES = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
BAND_LABELS = ["31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k"]
MIN_GAIN, MAX_GAIN = -12.0, 12.0

PRESETS: dict[str, list[float]] = {
    "Flat": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    "Bass Boost": [6, 5, 4, 2, 0, 0, 0, 0, 0, 0],
    "Treble Boost": [0, 0, 0, 0, 0, 1, 2, 4, 5, 6],
    "Vocal": [-2, -1, 0, 2, 4, 4, 3, 1, 0, -1],
    "Rock": [5, 4, 2, 0, -1, 0, 2, 3, 4, 5],
    "Pop": [-1, 1, 3, 4, 2, 0, -1, -1, 1, 2],
    "Jazz": [4, 3, 1, 2, -1, -1, 0, 1, 3, 4],
    "Classical": [4, 3, 2, 1, -1, -1, 0, 2, 3, 4],
    "Dance": [6, 5, 2, 0, 0, -1, 1, 2, 4, 5],
    "Loudness": [6, 4, 0, -2, -2, 0, 2, 4, 5, 6],
}


def sanitize_bands(bands) -> list[float]:
    values = []
    source = list(bands) if isinstance(bands, (list, tuple)) else []
    for i in range(len(BAND_FREQUENCIES)):
        try:
            value = float(source[i])
        except (IndexError, TypeError, ValueError):
            value = 0.0
        values.append(max(MIN_GAIN, min(MAX_GAIN, value)))
    return values


def is_flat(bands) -> bool:
    return all(abs(v) < 0.01 for v in sanitize_bands(bands))


def mpv_af_string(bands, *, normalize: bool = False) -> str:
    """Render bands as an mpv --af chain (empty string = no filter).

    Uses one peaking biquad per non-zero band, which mpv's ffmpeg-based
    audio filters support everywhere: equalizer=f=..:width_type=o:width=1:g=..
    """
    filters = []
    for freq, gain in zip(BAND_FREQUENCIES, sanitize_bands(bands)):
        if abs(gain) >= 0.01:
            filters.append(f"equalizer=f={freq}:width_type=o:width=1:g={gain:.1f}")
    if normalize:
        filters.append("loudnorm")
    return ",".join(filters)
