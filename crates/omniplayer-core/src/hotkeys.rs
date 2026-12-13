//! Remappable hotkey definitions.
//!
//! Key strings use a canonical syntax: `"Space"`, `"Ctrl+O"`, `"Shift+Left"`,
//! `"PageDown"`. The UI layer translates egui key events into this syntax, so
//! this module stays UI-free and conflict detection is unit-testable.

use std::collections::HashMap;

/// (action id, human label, default key)
pub const ACTIONS: &[(&str, &str, &str)] = &[
    ("play_pause", "Play / Pause", "Space"),
    ("stop", "Stop", "S"),
    ("seek_forward", "Seek forward", "Right"),
    ("seek_backward", "Seek backward", "Left"),
    ("seek_forward_big", "Seek forward (big)", "Ctrl+Right"),
    ("seek_backward_big", "Seek backward (big)", "Ctrl+Left"),
    ("volume_up", "Volume up", "Up"),
    ("volume_down", "Volume down", "Down"),
    ("mute", "Mute / Unmute", "M"),
    ("fullscreen", "Fullscreen", "F"),
    ("exit_fullscreen", "Exit fullscreen / mini mode", "Escape"),
    ("next", "Next item", "PageDown"),
    ("previous", "Previous item", "PageUp"),
    ("open_file", "Open file(s)", "Ctrl+O"),
    ("open_folder", "Open folder", "Ctrl+Shift+O"),
    ("open_url", "Open URL", "Ctrl+U"),
    ("playlist_toggle", "Show / hide playlist", "P"),
    ("mini_mode", "Mini mode", "Ctrl+M"),
    ("always_on_top", "Always on top", "T"),
    ("screenshot", "Capture frame", "Ctrl+E"),
    ("speed_up", "Speed up", "C"),
    ("speed_down", "Speed down", "X"),
    ("speed_reset", "Speed reset (1.0x)", "Z"),
    ("ab_repeat", "A-B repeat (set A / set B / clear)", "R"),
    ("bookmark_add", "Add bookmark", "Ctrl+B"),
    ("bookmark_list", "Bookmarks", "B"),
    ("subtitle_delay_minus", "Subtitle delay -0.1s", "Shift+Left"),
    ("subtitle_delay_plus", "Subtitle delay +0.1s", "Shift+Right"),
    ("audio_delay_minus", "Audio delay -0.1s", "Shift+Down"),
    ("audio_delay_plus", "Audio delay +0.1s", "Shift+Up"),
    ("preferences", "Preferences", "Ctrl+Comma"),
    ("quit", "Quit", "Ctrl+Q"),
];

pub fn default_hotkeys() -> HashMap<String, String> {
    ACTIONS
        .iter()
        .map(|(id, _, key)| (id.to_string(), key.to_string()))
        .collect()
}

/// Canonical form for comparison: `"ctrl + o"` -> `"Ctrl+O"`,
/// `"shift+ctrl+o"` -> `"Ctrl+Shift+O"`.
pub fn normalize_key(key: &str) -> String {
    let modifiers = [
        ("ctrl", "Ctrl"),
        ("control", "Ctrl"),
        ("alt", "Alt"),
        ("shift", "Shift"),
        ("meta", "Meta"),
        ("cmd", "Meta"),
        ("super", "Meta"),
        ("command", "Meta"),
    ];
    let mut mods: Vec<&str> = Vec::new();
    let mut rest: Vec<String> = Vec::new();
    for part in key.split('+') {
        let part = part.trim();
        if part.is_empty() {
            continue;
        }
        let low = part.to_lowercase();
        if let Some((_, canon)) = modifiers.iter().find(|(name, _)| *name == low) {
            if !mods.contains(canon) {
                mods.push(canon);
            }
        } else if part.chars().count() == 1 {
            rest.push(part.to_uppercase());
        } else {
            // Title-case words: "pagedown" -> "Pagedown"; keep inner case for
            // already-canonical names like "PageDown".
            let mut chars = part.chars();
            let first = chars.next().unwrap().to_uppercase().to_string();
            rest.push(first + chars.as_str());
        }
    }
    let order = |m: &str| match m {
        "Ctrl" => 0,
        "Alt" => 1,
        "Shift" => 2,
        _ => 3,
    };
    mods.sort_by_key(|m| order(m));
    let mut out: Vec<String> = mods.iter().map(|s| s.to_string()).collect();
    out.extend(rest);
    out.join("+")
}

/// Defaults overlaid with the user's saved bindings (unknown actions dropped,
/// empty string = unbound).
pub fn merge_hotkeys(saved: &HashMap<String, String>) -> HashMap<String, String> {
    let mut merged = default_hotkeys();
    for (action, key) in saved {
        if merged.contains_key(action) {
            merged.insert(
                action.clone(),
                if key.is_empty() {
                    String::new()
                } else {
                    normalize_key(key)
                },
            );
        }
    }
    merged
}

/// Map of key -> actions bound to it, only for keys with 2+ actions.
pub fn find_conflicts(bindings: &HashMap<String, String>) -> HashMap<String, Vec<String>> {
    let mut by_key: HashMap<String, Vec<String>> = HashMap::new();
    for (action, key) in bindings {
        if !key.is_empty() {
            by_key.entry(key.clone()).or_default().push(action.clone());
        }
    }
    by_key.retain(|_, actions| actions.len() > 1);
    for actions in by_key.values_mut() {
        actions.sort();
    }
    by_key
}

/// Reverse lookup: which action (if any) is bound to this canonical key?
pub fn action_for_key<'a>(bindings: &'a HashMap<String, String>, key: &str) -> Option<&'a str> {
    // Deterministic: ACTIONS order wins if the user created a conflict.
    for (id, _, _) in ACTIONS {
        if bindings.get(*id).map(|k| k.as_str()) == Some(key) {
            return Some(id);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalize() {
        assert_eq!(normalize_key("ctrl + o"), "Ctrl+O");
        assert_eq!(normalize_key("shift+ctrl+O"), "Ctrl+Shift+O");
        assert_eq!(normalize_key("Space"), "Space");
        assert_eq!(normalize_key(""), "");
        assert_eq!(normalize_key("cmd+q"), "Meta+Q");
    }

    #[test]
    fn defaults_have_no_conflicts() {
        assert_eq!(ACTIONS.len(), 32);
        assert!(find_conflicts(&default_hotkeys()).is_empty());
    }

    #[test]
    fn merge_and_conflicts() {
        let mut saved = HashMap::new();
        saved.insert("play_pause".to_string(), "k".to_string());
        saved.insert("bogus_action".to_string(), "J".to_string());
        saved.insert("stop".to_string(), String::new());
        let merged = merge_hotkeys(&saved);
        assert_eq!(merged["play_pause"], "K");
        assert_eq!(merged["stop"], "");
        assert!(!merged.contains_key("bogus_action"));

        let mut clash = default_hotkeys();
        clash.insert("mute".to_string(), "Space".to_string());
        let conflicts = find_conflicts(&clash);
        assert_eq!(conflicts["Space"], vec!["mute", "play_pause"]);
        // ACTIONS order: play_pause comes before mute.
        assert_eq!(action_for_key(&clash, "Space"), Some("play_pause"));
        assert_eq!(action_for_key(&clash, "F"), Some("fullscreen"));
        assert_eq!(action_for_key(&clash, "F9"), None);
    }
}
