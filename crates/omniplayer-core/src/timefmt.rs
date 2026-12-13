//! Time formatting / parsing for seek bar, go-to-time and bookmarks.

/// `3723.4` -> `"1:02:03"`, `83.0` -> `"1:23"`, negative/NaN -> `"0:00"`.
pub fn format_time(secs: f64) -> String {
    if !secs.is_finite() || secs < 0.0 {
        return "0:00".to_string();
    }
    let total = secs as u64;
    let (h, m, s) = (total / 3600, (total % 3600) / 60, total % 60);
    if h > 0 {
        format!("{h}:{m:02}:{s:02}")
    } else {
        format!("{m}:{s:02}")
    }
}

/// Parse `"90"`, `"1:30"`, `"1:02:03"`, `"1m30s"`, `"2h"`, `"45s"`.
pub fn parse_time(text: &str) -> Option<f64> {
    let t = text.trim().to_lowercase();
    if t.is_empty() {
        return None;
    }
    if t.contains(':') {
        let mut total = 0.0f64;
        for part in t.split(':') {
            let v: f64 = part.trim().parse().ok()?;
            if v < 0.0 {
                return None;
            }
            total = total * 60.0 + v;
        }
        return Some(total);
    }
    if t.chars().any(|c| c.is_alphabetic()) {
        let mut total = 0.0f64;
        let mut num = String::new();
        let mut seen = false;
        for c in t.chars() {
            if c.is_ascii_digit() || c == '.' {
                num.push(c);
            } else if c.is_whitespace() {
                continue;
            } else {
                let v: f64 = num.parse().ok()?;
                num.clear();
                total += v * match c {
                    'h' => 3600.0,
                    'm' => 60.0,
                    's' => 1.0,
                    _ => return None,
                };
                seen = true;
            }
        }
        if !num.is_empty() {
            // Trailing bare number counts as seconds ("1m30" -> 90).
            total += num.parse::<f64>().ok()?;
            seen = true;
        }
        return if seen { Some(total) } else { None };
    }
    let v: f64 = t.parse().ok()?;
    if v < 0.0 {
        None
    } else {
        Some(v)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn formats() {
        assert_eq!(format_time(0.0), "0:00");
        assert_eq!(format_time(83.9), "1:23");
        assert_eq!(format_time(3723.0), "1:02:03");
        assert_eq!(format_time(-5.0), "0:00");
        assert_eq!(format_time(f64::NAN), "0:00");
    }

    #[test]
    fn parses() {
        assert_eq!(parse_time("90"), Some(90.0));
        assert_eq!(parse_time("1:30"), Some(90.0));
        assert_eq!(parse_time("1:02:03"), Some(3723.0));
        assert_eq!(parse_time("1m30s"), Some(90.0));
        assert_eq!(parse_time("2h"), Some(7200.0));
        assert_eq!(parse_time(""), None);
        assert_eq!(parse_time("abc"), None);
        assert_eq!(parse_time("-3"), None);
    }
}
