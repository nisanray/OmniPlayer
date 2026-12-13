//! Playlist model + M3U/M3U8 read/write.

use crate::media::title_for_path;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PlaylistItem {
    pub path: String,
    pub title: String,
}

impl PlaylistItem {
    pub fn new(path: impl Into<String>) -> Self {
        let path = path.into();
        let title = title_for_path(&path);
        Self { path, title }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "lowercase")]
pub enum RepeatMode {
    #[default]
    Off,
    All,
    One,
}

impl RepeatMode {
    pub fn next(self) -> Self {
        match self {
            RepeatMode::Off => RepeatMode::All,
            RepeatMode::All => RepeatMode::One,
            RepeatMode::One => RepeatMode::Off,
        }
    }
    pub fn label(self) -> &'static str {
        match self {
            RepeatMode::Off => "Repeat: Off",
            RepeatMode::All => "Repeat: All",
            RepeatMode::One => "Repeat: One",
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct Playlist {
    pub items: Vec<PlaylistItem>,
    pub current: Option<usize>,
    pub repeat: RepeatMode,
    pub shuffle: bool,
    rng_state: u64,
}

impl Playlist {
    pub fn new() -> Self {
        Self {
            rng_state: 0x9E37_79B9_7F4A_7C15,
            ..Default::default()
        }
    }

    pub fn add(&mut self, path: impl Into<String>) -> usize {
        self.items.push(PlaylistItem::new(path));
        self.items.len() - 1
    }

    pub fn remove(&mut self, index: usize) -> bool {
        if index >= self.items.len() {
            return false;
        }
        self.items.remove(index);
        self.current = match self.current {
            Some(c) if c == index => None,
            Some(c) if c > index => Some(c - 1),
            other => other,
        };
        true
    }

    pub fn clear(&mut self) {
        self.items.clear();
        self.current = None;
    }

    pub fn current_item(&self) -> Option<&PlaylistItem> {
        self.current.and_then(|i| self.items.get(i))
    }

    fn next_rand(&mut self) -> u64 {
        // xorshift64* - enough for shuffle, no rand dependency in core.
        let mut x = self.rng_state;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.rng_state = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// Index to play after the current one ends / user presses Next.
    /// `auto` = track finished naturally (Repeat One only applies then).
    pub fn advance(&mut self, auto: bool) -> Option<usize> {
        if self.items.is_empty() {
            return None;
        }
        if auto && self.repeat == RepeatMode::One {
            return self.current.or(Some(0));
        }
        if self.shuffle && self.items.len() > 1 {
            loop {
                let idx = (self.next_rand() % self.items.len() as u64) as usize;
                if Some(idx) != self.current {
                    return Some(idx);
                }
            }
        }
        match self.current {
            None => Some(0),
            Some(c) if c + 1 < self.items.len() => Some(c + 1),
            Some(_) => {
                if self.repeat == RepeatMode::All || !auto {
                    Some(0)
                } else {
                    None
                }
            }
        }
    }

    pub fn previous(&mut self) -> Option<usize> {
        if self.items.is_empty() {
            return None;
        }
        if self.shuffle && self.items.len() > 1 {
            return self.advance(false);
        }
        match self.current {
            None => Some(self.items.len() - 1),
            Some(0) => Some(self.items.len() - 1),
            Some(c) => Some(c - 1),
        }
    }

    /// Serialize as extended M3U.
    pub fn to_m3u(&self) -> String {
        let mut out = String::from("#EXTM3U\n");
        for item in &self.items {
            out.push_str(&format!("#EXTINF:-1,{}\n{}\n", item.title, item.path));
        }
        out
    }

    /// Parse M3U/M3U8 text. Relative entries are resolved against `base_dir`
    /// (the folder containing the playlist file) when given.
    pub fn from_m3u(text: &str, base_dir: Option<&str>) -> Vec<PlaylistItem> {
        let mut items = Vec::new();
        let mut pending_title: Option<String> = None;
        for raw in text.lines() {
            let line = raw.trim();
            if line.is_empty() {
                continue;
            }
            if let Some(rest) = line.strip_prefix("#EXTINF:") {
                pending_title = rest
                    .split_once(',')
                    .map(|(_, title)| title.trim().to_string())
                    .filter(|t| !t.is_empty());
                continue;
            }
            if line.starts_with('#') {
                continue;
            }
            let path = resolve_path(line, base_dir);
            let mut item = PlaylistItem::new(path);
            if let Some(title) = pending_title.take() {
                item.title = title;
            }
            items.push(item);
        }
        items
    }
}

fn resolve_path(entry: &str, base_dir: Option<&str>) -> String {
    if crate::media::is_url(entry) || is_absolute(entry) {
        return entry.to_string();
    }
    match base_dir {
        Some(base) if !base.is_empty() => {
            let sep = if base.contains('\\') && !base.contains('/') {
                '\\'
            } else {
                '/'
            };
            format!("{}{}{}", base.trim_end_matches(['/', '\\']), sep, entry)
        }
        _ => entry.to_string(),
    }
}

fn is_absolute(path: &str) -> bool {
    path.starts_with('/')
        || path.starts_with("\\\\")
        || (path.len() > 2
            && path.as_bytes()[1] == b':'
            && (path.as_bytes()[2] == b'\\' || path.as_bytes()[2] == b'/'))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn playlist(n: usize) -> Playlist {
        let mut p = Playlist::new();
        for i in 0..n {
            p.add(format!("/media/track{i}.mp4"));
        }
        p
    }

    #[test]
    fn advance_modes() {
        let mut p = playlist(3);
        p.current = Some(2);
        assert_eq!(p.advance(true), None); // repeat off, natural end
        assert_eq!(p.advance(false), Some(0)); // manual next wraps
        p.repeat = RepeatMode::All;
        assert_eq!(p.advance(true), Some(0));
        p.repeat = RepeatMode::One;
        p.current = Some(1);
        assert_eq!(p.advance(true), Some(1));
        assert_eq!(p.advance(false), Some(2)); // manual next ignores repeat-one
        assert_eq!(p.previous(), Some(0));
    }

    #[test]
    fn shuffle_never_repeats_current() {
        let mut p = playlist(5);
        p.shuffle = true;
        p.current = Some(2);
        for _ in 0..50 {
            assert_ne!(p.advance(false), Some(2));
        }
    }

    #[test]
    fn remove_adjusts_current() {
        let mut p = playlist(3);
        p.current = Some(2);
        assert!(p.remove(0));
        assert_eq!(p.current, Some(1));
        assert!(p.remove(1));
        assert_eq!(p.current, None);
        assert!(!p.remove(9));
    }

    #[test]
    fn m3u_round_trip() {
        let mut p = playlist(2);
        p.items[0].title = "First Song".into();
        let text = p.to_m3u();
        let items = Playlist::from_m3u(&text, None);
        assert_eq!(items.len(), 2);
        assert_eq!(items[0].title, "First Song");
        assert_eq!(items[1].path, "/media/track1.mp4");
    }

    #[test]
    fn m3u_relative_and_url() {
        let text = "#EXTM3U\n#EXTINF:123,Rel\nsub/clip.mp4\nhttps://x.test/a.mp4\n";
        let items = Playlist::from_m3u(text, Some("/home/u/lists"));
        assert_eq!(items[0].path, "/home/u/lists/sub/clip.mp4");
        assert_eq!(items[0].title, "Rel");
        assert_eq!(items[1].path, "https://x.test/a.mp4");
    }
}
