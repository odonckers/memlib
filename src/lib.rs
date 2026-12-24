#![doc = include_str!("../README.md")]
pub mod config;
mod file;
mod index;
mod log;
pub mod priming;
mod store;
mod times;

use std::fs::{self, DirBuilder};
use std::io;
use std::os::unix::fs::{DirBuilderExt as _, PermissionsExt as _};
use std::path::{Path, PathBuf};
use std::time::Duration;

pub use botd_memory_server::{ApiError, Code, body, curation, memory};
pub use store::Store;

/// Dedicated storage locations. Their parent directories must be private
/// to the store owner. Opening a store narrows directory modes to 0700.
#[derive(Debug, Clone)]
pub struct StorePaths {
    /// One subdirectory of Markdown files per mind.
    pub minds: PathBuf,
    /// Rebuildable search index.
    pub index: PathBuf,
    /// Durable priming and citation history.
    pub log: PathBuf,
}

impl StorePaths {
    /// Use a single dedicated directory for all files.
    pub fn under(root: impl AsRef<Path>) -> Self {
        let root = root.as_ref();
        Self {
            minds: root.join("minds"),
            index: root.join("index.db"),
            log: root.join("primings.jsonl"),
        }
    }
}

/// How botd-mem fills a priming: the `[priming]` table of its
/// `config.toml`.
#[derive(Debug, Clone, PartialEq)]
pub struct Settings {
    /// Percent of weight each fresh citation adds to a match.
    pub citation_weight: u16,
    pub citation_half_life: Duration,
    pub recent_window: Duration,
    pub due_window: Duration,
    /// How many characters of the event the cued layer searches with.
    pub search_chars: usize,
}

fn require_directory(dir: &Path) -> io::Result<()> {
    if dir.symlink_metadata()?.is_dir() {
        Ok(())
    } else {
        Err(io::Error::other(
            "Expected a directory without a symbolic link.",
        ))
    }
}

/// Creates `dir` readable only by its owner, or narrows an existing one.
/// Refuses a symbolic link at the final component.
pub fn private_dir(dir: &Path) -> io::Result<()> {
    DirBuilder::new().recursive(true).mode(0o700).create(dir)?;
    require_directory(dir)?;
    fs::set_permissions(dir, fs::Permissions::from_mode(0o700))
}
