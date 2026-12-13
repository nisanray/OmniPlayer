//! OmniPlayer core logic.
//!
//! Everything in this crate is pure Rust with no UI and no playback-engine
//! dependency, so it unit-tests headlessly on any platform. The egui app in
//! `crates/omniplayer` is a thin shell over these types plus libmpv.

pub mod bookmarks;
pub mod config;
pub mod equalizer;
pub mod hotkeys;
pub mod media;
pub mod playlist;
pub mod skin;
pub mod timefmt;
