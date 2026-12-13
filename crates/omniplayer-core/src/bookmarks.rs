//! Per-file bookmarks (persisted in config).

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Bookmark {
    pub time: f64,
    #[serde(default)]
    pub label: String,
}

/// Insert keeping the list sorted by time; a bookmark within 0.5s of an
/// existing one replaces its label instead of duplicating. Returns true if
/// a new bookmark was added.
pub fn add_bookmark(list: &mut Vec<Bookmark>, time: f64, label: &str) -> bool {
    if !time.is_finite() || time < 0.0 {
        return false;
    }
    if let Some(existing) = list.iter_mut().find(|b| (b.time - time).abs() < 0.5) {
        if !label.is_empty() {
            existing.label = label.to_string();
        }
        return false;
    }
    list.push(Bookmark {
        time,
        label: label.to_string(),
    });
    list.sort_by(|a, b| a.time.partial_cmp(&b.time).unwrap());
    true
}

pub fn remove_bookmark(list: &mut Vec<Bookmark>, index: usize) -> bool {
    if index < list.len() {
        list.remove(index);
        true
    } else {
        false
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn add_sorted_and_dedupe() {
        let mut list = Vec::new();
        assert!(add_bookmark(&mut list, 90.0, "b"));
        assert!(add_bookmark(&mut list, 10.0, "a"));
        assert!(!add_bookmark(&mut list, 90.2, "b2"));
        assert_eq!(list.len(), 2);
        assert_eq!(list[0].label, "a");
        assert_eq!(list[1].label, "b2");
        assert!(!add_bookmark(&mut list, -1.0, "x"));
        assert!(remove_bookmark(&mut list, 0));
        assert!(!remove_bookmark(&mut list, 9));
    }
}
