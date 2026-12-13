"""Time formatting/parsing helpers (no Qt)."""
from __future__ import annotations


def format_time(seconds: float | None) -> str:
    """123.4 -> '02:03', 3725 -> '1:02:05', None/negative -> '00:00'."""
    if seconds is None:
        return "00:00"
    try:
        total = int(max(0.0, float(seconds)))
    except (TypeError, ValueError):
        return "00:00"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_time_ms(seconds: float | None) -> str:
    if seconds is None:
        return "00:00.000"
    value = max(0.0, float(seconds))
    whole = int(value)
    ms = int(round((value - whole) * 1000))
    if ms == 1000:
        whole += 1
        ms = 0
    return f"{format_time(whole)}.{ms:03d}"


def parse_time(text: str) -> float:
    """Parse '90', '1:30', '1:02:03.5' into seconds. Raises ValueError."""
    text = (text or "").strip()
    if not text:
        raise ValueError("empty time")
    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError(f"invalid time: {text!r}")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise ValueError(f"invalid time: {text!r}") from None
    if any(n < 0 for n in nums):
        raise ValueError(f"invalid time: {text!r}")
    seconds = 0.0
    for n in nums:
        seconds = seconds * 60 + n
    return seconds


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
