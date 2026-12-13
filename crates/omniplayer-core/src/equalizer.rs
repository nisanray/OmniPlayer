//! 10-band equalizer model + mpv audio-filter rendering.

pub const BAND_FREQUENCIES: [u32; 10] = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
pub const BAND_LABELS: [&str; 10] = [
    "31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k",
];
pub const MIN_GAIN: f64 = -12.0;
pub const MAX_GAIN: f64 = 12.0;

pub const PRESETS: &[(&str, [f64; 10])] = &[
    ("Flat", [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]),
    (
        "Bass Boost",
        [6.0, 5.0, 4.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
    ),
    (
        "Treble Boost",
        [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 4.0, 5.0, 6.0],
    ),
    (
        "Vocal",
        [-2.0, -1.0, 0.0, 2.0, 4.0, 4.0, 3.0, 1.0, 0.0, -1.0],
    ),
    ("Rock", [5.0, 4.0, 2.0, 0.0, -1.0, 0.0, 2.0, 3.0, 4.0, 5.0]),
    ("Pop", [-1.0, 1.0, 3.0, 4.0, 2.0, 0.0, -1.0, -1.0, 1.0, 2.0]),
    ("Jazz", [4.0, 3.0, 1.0, 2.0, -1.0, -1.0, 0.0, 1.0, 3.0, 4.0]),
    (
        "Classical",
        [4.0, 3.0, 2.0, 1.0, -1.0, -1.0, 0.0, 2.0, 3.0, 4.0],
    ),
    ("Dance", [6.0, 5.0, 2.0, 0.0, 0.0, -1.0, 1.0, 2.0, 4.0, 5.0]),
    (
        "Loudness",
        [6.0, 4.0, 0.0, -2.0, -2.0, 0.0, 2.0, 4.0, 5.0, 6.0],
    ),
];

pub fn preset_bands(name: &str) -> Option<[f64; 10]> {
    PRESETS.iter().find(|(n, _)| *n == name).map(|(_, b)| *b)
}

pub fn sanitize_bands(bands: &[f64]) -> [f64; 10] {
    let mut out = [0.0; 10];
    for (i, slot) in out.iter_mut().enumerate() {
        let v = bands.get(i).copied().unwrap_or(0.0);
        *slot = if v.is_finite() {
            v.clamp(MIN_GAIN, MAX_GAIN)
        } else {
            0.0
        };
    }
    out
}

pub fn is_flat(bands: &[f64]) -> bool {
    sanitize_bands(bands).iter().all(|v| v.abs() < 0.01)
}

/// Render bands as an mpv `--af` chain (empty string = no filter).
/// One peaking biquad per non-zero band; optional loudnorm at the end.
pub fn mpv_af_string(bands: &[f64], normalize: bool) -> String {
    let bands = sanitize_bands(bands);
    let mut filters: Vec<String> = Vec::new();
    for (freq, gain) in BAND_FREQUENCIES.iter().zip(bands.iter()) {
        if gain.abs() >= 0.01 {
            filters.push(format!(
                "equalizer=f={freq}:width_type=o:width=1:g={gain:.1}"
            ));
        }
    }
    if normalize {
        filters.push("loudnorm".to_string());
    }
    filters.join(",")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn presets_and_sanitize() {
        assert_eq!(PRESETS.len(), 10);
        assert!(is_flat(&preset_bands("Flat").unwrap()));
        assert_eq!(
            sanitize_bands(&[99.0, -99.0]),
            [12.0, -12.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        );
        assert!(preset_bands("Nope").is_none());
    }

    #[test]
    fn af_string() {
        assert_eq!(mpv_af_string(&[0.0; 10], false), "");
        assert_eq!(mpv_af_string(&[0.0; 10], true), "loudnorm");
        let s = mpv_af_string(&preset_bands("Bass Boost").unwrap(), false);
        assert!(s.starts_with("equalizer=f=31:width_type=o:width=1:g=6.0"));
        assert_eq!(s.matches("equalizer=").count(), 4);
    }
}
