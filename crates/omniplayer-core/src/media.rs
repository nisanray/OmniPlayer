//! Media file classification helpers.

pub const VIDEO_EXTENSIONS: &[&str] = &[
    "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg", "ts", "m2ts", "3gp",
    "ogv", "rmvb", "vob", "asf", "f4v",
];
pub const AUDIO_EXTENSIONS: &[&str] = &[
    "mp3", "flac", "wav", "ogg", "opus", "m4a", "aac", "wma", "ape", "aiff", "alac", "mid",
];
pub const SUBTITLE_EXTENSIONS: &[&str] = &["srt", "ass", "ssa", "vtt", "sub", "smi", "sbv"];
pub const PLAYLIST_EXTENSIONS: &[&str] = &["m3u", "m3u8", "pls"];

pub fn extension_of(path: &str) -> String {
    let name = path.rsplit(['/', '\\']).next().unwrap_or(path);
    match name.rsplit_once('.') {
        Some((stem, ext)) if !stem.is_empty() => ext.to_lowercase(),
        _ => String::new(),
    }
}

pub fn is_url(value: &str) -> bool {
    let v = value.trim().to_lowercase();
    v.starts_with("http://")
        || v.starts_with("https://")
        || v.starts_with("rtsp://")
        || v.starts_with("rtmp://")
        || v.starts_with("ftp://")
}

pub fn is_media_file(path: &str) -> bool {
    is_url(path)
        || VIDEO_EXTENSIONS.contains(&extension_of(path).as_str())
        || AUDIO_EXTENSIONS.contains(&extension_of(path).as_str())
}

pub fn is_subtitle_file(path: &str) -> bool {
    SUBTITLE_EXTENSIONS.contains(&extension_of(path).as_str())
}

pub fn is_playlist_file(path: &str) -> bool {
    PLAYLIST_EXTENSIONS.contains(&extension_of(path).as_str())
}

/// Human title for a path/URL: file stem, or the URL itself if opaque.
pub fn title_for_path(path: &str) -> String {
    if is_url(path) {
        let trimmed = path.trim_end_matches('/');
        let last = trimmed.rsplit('/').next().unwrap_or(trimmed);
        let last = last.split(['?', '#']).next().unwrap_or(last);
        if last.is_empty() || !last.contains('.') {
            return path.to_string();
        }
        return percent_decode(last);
    }
    let name = path.rsplit(['/', '\\']).next().unwrap_or(path);
    match name.rsplit_once('.') {
        Some((stem, _)) if !stem.is_empty() => stem.to_string(),
        _ => name.to_string(),
    }
}

fn percent_decode(s: &str) -> String {
    let bytes = s.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let Ok(v) = u8::from_str_radix(&s[i + 1..i + 3], 16) {
                out.push(v);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classification() {
        assert!(is_media_file("C:\\Movies\\Film.MKV"));
        assert!(is_media_file("/home/u/song.flac"));
        assert!(is_media_file("https://example.com/stream"));
        assert!(!is_media_file("notes.txt"));
        assert!(is_subtitle_file("film.en.srt"));
        assert!(is_playlist_file("list.m3u8"));
    }

    #[test]
    fn titles() {
        assert_eq!(title_for_path("/a/b/My Movie.mkv"), "My Movie");
        assert_eq!(title_for_path("C:\\x\\song.mp3"), "song");
        assert_eq!(
            title_for_path("https://x.test/My%20Clip.mp4?token=1"),
            "My Clip.mp4"
        );
        assert_eq!(title_for_path("https://x.test/live"), "https://x.test/live");
    }
}
