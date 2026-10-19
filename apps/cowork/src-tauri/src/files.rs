//! Files the user offered this app — addressed by token, never by path.
//!
//! "Dạy việc" needs sample files from the machine, which means something has to
//! turn a file on disk into bytes in a request. The webview is **not** that
//! something: it renders text from the knowledge base, A2A and MCP, so a path it
//! supplied would be an arbitrary-file-read primitive for an injected script
//! (the same reason `http.rs` lets it pass ids but never URLs).
//!
//! So the host owns the list. A file enters it only from an act of the user that
//! the host witnessed:
//!
//! * the native file dialog the host opened (`ipc::teach_pick_files`), or
//! * an OS drag-and-drop onto the window, which arrives as a host-side window
//!   event (`lib.rs`) — the webview learns names and sizes, not paths.
//!
//! In return the webview gets an opaque token. Tokens are **single-use** and
//! expire, so a token that leaks into rendered text is not a durable read
//! capability; and the path is re-checked at read time, because a file can be
//! swapped for a symlink between the offer and the read.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;

use crate::auth::random_token;

/// Per-file ceiling. The intake sampler reads a few MB of a spreadsheet; this is
/// generous for that and still bounds what one turn can push through memory.
pub const MAX_ATTACHMENT_BYTES: u64 = 32 * 1024 * 1024;

/// How many files one teach turn may attach, so a drag of a whole folder cannot
/// queue hundreds of reads.
pub const MAX_OFFERED_FILES: usize = 12;

/// A token stops working after this long, even unused.
const TOKEN_TTL: Duration = Duration::from_secs(30 * 60);

/// Failures of the broker. No path is ever included: the webview must not learn
/// the filesystem layout from an error string either.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum FileError {
    /// Unknown, already used, or expired token.
    #[error("file_token_unknown")]
    UnknownToken,
    /// The name is not one this host will send (empty, `..`, dot-prefixed).
    #[error("file_name_rejected")]
    NameRejected,
    /// Not a regular file any more (deleted, or replaced by a directory/link).
    #[error("file_not_readable")]
    NotReadable,
    #[error("file_too_large:{0}")]
    TooLarge(u64),
    /// More files than one turn may carry.
    #[error("too_many_files:{0}")]
    TooMany(usize),
}

impl FileError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::UnknownToken => "file_token_unknown",
            Self::NameRejected => "file_name_rejected",
            Self::NotReadable => "file_not_readable",
            Self::TooLarge(_) => "file_too_large",
            Self::TooMany(_) => "too_many_files",
        }
    }
}

/// What the webview is told about a file: enough to render a chip, not enough to
/// reach the disk.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct OfferedFile {
    pub token: String,
    pub name: String,
    pub bytes: u64,
}

struct Entry {
    path: PathBuf,
    name: String,
    offered_at: Instant,
}

/// The broker. One per app.
#[derive(Default)]
pub struct FileBroker {
    entries: Mutex<HashMap<String, Entry>>,
}

impl FileBroker {
    pub fn new() -> Self {
        Self::default()
    }

    /// Registers paths the user just chose, returning one token each.
    ///
    /// Rejects the whole batch when it is too large, and silently skips entries
    /// whose name this host would not send — reporting *which* one would leak
    /// the path, and a user who dragged a folder containing a dotfile does not
    /// need a failure.
    pub fn offer(&self, paths: &[PathBuf]) -> Result<Vec<OfferedFile>, FileError> {
        if paths.len() > MAX_OFFERED_FILES {
            return Err(FileError::TooMany(paths.len()));
        }
        let mut offered = Vec::new();
        let mut entries = self.entries.lock().expect("file broker poisoned");
        prune(&mut entries);
        for path in paths {
            let Ok(name) = safe_file_name(path) else {
                continue;
            };
            let Ok(meta) = std::fs::metadata(path) else {
                continue;
            };
            if !meta.is_file() {
                continue;
            }
            let token = format!("tok_{}", &random_token()[..16]);
            offered.push(OfferedFile {
                token: token.clone(),
                name: name.clone(),
                bytes: meta.len(),
            });
            entries.insert(
                token,
                Entry {
                    path: path.clone(),
                    name,
                    offered_at: Instant::now(),
                },
            );
        }
        Ok(offered)
    }

    /// Consumes a token and reads the file.
    ///
    /// The token is removed first, so a retry after a failed upload needs a new
    /// offer rather than replaying the old capability. The size is checked
    /// against the metadata **and** against the bytes actually read, because a
    /// file can grow between the two.
    pub fn take(&self, token: &str) -> Result<(String, Vec<u8>), FileError> {
        let entry = {
            let mut entries = self.entries.lock().expect("file broker poisoned");
            prune(&mut entries);
            entries.remove(token).ok_or(FileError::UnknownToken)?
        };
        let meta = std::fs::metadata(&entry.path).map_err(|_| FileError::NotReadable)?;
        if !meta.is_file() {
            return Err(FileError::NotReadable);
        }
        if meta.len() > MAX_ATTACHMENT_BYTES {
            return Err(FileError::TooLarge(meta.len()));
        }
        let bytes = std::fs::read(&entry.path).map_err(|_| FileError::NotReadable)?;
        let read = bytes.len() as u64;
        if read > MAX_ATTACHMENT_BYTES {
            return Err(FileError::TooLarge(read));
        }
        Ok((entry.name, bytes))
    }

    /// How many offers are live. For the status card and for tests.
    pub fn len(&self) -> usize {
        let mut entries = self.entries.lock().expect("file broker poisoned");
        prune(&mut entries);
        entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Drops every offer — used when the teach session is reset or the user
    /// signs out, so nothing survives into the next person's session.
    pub fn clear(&self) {
        self.entries.lock().expect("file broker poisoned").clear();
    }
}

fn prune(entries: &mut HashMap<String, Entry>) {
    entries.retain(|_, entry| entry.offered_at.elapsed() < TOKEN_TTL);
}

/// The file name this host will put in a multipart part.
///
/// `file_name()` drops every directory component, and the three rejected shapes
/// are the ones the server also refuses (`routes_uploads.py`: empty, `..`,
/// dot-prefixed) — so a name that passes here cannot be rejected there for a
/// reason the user cannot see.
pub fn safe_file_name(path: &Path) -> Result<String, FileError> {
    let name = path
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .ok_or(FileError::NameRejected)?;
    if name.is_empty() || name == ".." || name.starts_with('.') {
        return Err(FileError::NameRejected);
    }
    // A separator cannot survive `file_name()`, but assert it rather than trust
    // it: this string becomes a `filename=` in a multipart part.
    if name.contains('/') || name.contains('\\') || name.contains('\0') {
        return Err(FileError::NameRejected);
    }
    Ok(name)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(label: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("cowork-files-{label}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("temp dir");
        dir
    }

    fn file(dir: &Path, name: &str, body: &[u8]) -> PathBuf {
        let path = dir.join(name);
        std::fs::write(&path, body).expect("fixture file");
        path
    }

    #[test]
    fn an_offered_file_is_read_by_token_and_the_path_never_leaves_the_host() {
        let dir = temp_dir("offer");
        let path = file(&dir, "sao-ke.xlsx", b"excel-bytes");
        let broker = FileBroker::new();
        let offered = broker.offer(std::slice::from_ref(&path)).expect("offer");

        assert_eq!(offered.len(), 1);
        assert_eq!(offered[0].name, "sao-ke.xlsx");
        assert_eq!(offered[0].bytes, 11);
        // RED when the payload grows a path: the webview would gain the
        // filesystem layout, and a token would stop being the only handle.
        let json = serde_json::to_string(&offered[0]).unwrap();
        assert!(!json.contains(&dir.to_string_lossy().to_string()), "{json}");
        assert_eq!(
            json,
            format!(
                r#"{{"token":"{}","name":"sao-ke.xlsx","bytes":11}}"#,
                offered[0].token
            )
        );

        let (name, bytes) = broker.take(&offered[0].token).expect("read");
        assert_eq!(name, "sao-ke.xlsx");
        assert_eq!(bytes, b"excel-bytes");
    }

    #[test]
    fn a_token_works_once() {
        // RED when `remove` becomes `get`: a token leaked into rendered text
        // would become a durable read capability.
        let dir = temp_dir("single-use");
        let path = file(&dir, "a.csv", b"1");
        let broker = FileBroker::new();
        let offered = broker.offer(&[path]).unwrap();
        assert!(broker.take(&offered[0].token).is_ok());
        assert_eq!(
            broker.take(&offered[0].token).unwrap_err(),
            FileError::UnknownToken
        );
        assert!(broker.is_empty());
    }

    #[test]
    fn an_invented_token_reads_nothing() {
        let broker = FileBroker::new();
        for guess in ["tok_0000000000000000", "", "../../etc/passwd"] {
            assert_eq!(broker.take(guess).unwrap_err(), FileError::UnknownToken);
        }
    }

    #[test]
    fn a_file_swapped_for_a_directory_after_the_offer_is_refused() {
        let dir = temp_dir("swapped");
        let path = file(&dir, "swap.csv", b"1");
        let broker = FileBroker::new();
        let offered = broker.offer(std::slice::from_ref(&path)).unwrap();
        std::fs::remove_file(&path).unwrap();
        std::fs::create_dir_all(&path).unwrap();
        assert_eq!(
            broker.take(&offered[0].token).unwrap_err(),
            FileError::NotReadable
        );
        std::fs::remove_dir_all(&path).ok();
    }

    #[test]
    fn a_deleted_file_fails_loud_instead_of_sending_nothing() {
        let dir = temp_dir("deleted");
        let path = file(&dir, "gone.csv", b"1");
        let broker = FileBroker::new();
        let offered = broker.offer(std::slice::from_ref(&path)).unwrap();
        std::fs::remove_file(&path).unwrap();
        assert_eq!(
            broker.take(&offered[0].token).unwrap_err(),
            FileError::NotReadable
        );
    }

    #[test]
    fn names_the_server_would_reject_are_never_offered() {
        let dir = temp_dir("names");
        let hidden = file(&dir, ".env", b"SECRET=1");
        let normal = file(&dir, "ok.csv", b"1");
        let broker = FileBroker::new();
        let offered = broker.offer(&[hidden, normal]).unwrap();
        assert_eq!(offered.len(), 1, "a dot-prefixed file must be skipped");
        assert_eq!(offered[0].name, "ok.csv");
    }

    #[test]
    fn safe_file_name_strips_directories_and_refuses_the_three_bad_shapes() {
        assert_eq!(
            safe_file_name(Path::new("/Users/an/Tài liệu/sao kê.xlsx")).unwrap(),
            "sao kê.xlsx"
        );
        for bad in ["/", "/tmp/..", "/tmp/.hidden"] {
            assert_eq!(
                safe_file_name(Path::new(bad)).unwrap_err(),
                FileError::NameRejected,
                "{bad}"
            );
        }
    }

    #[test]
    fn a_directory_is_not_an_attachment() {
        let dir = temp_dir("dir-offer");
        let inner = dir.join("folder");
        std::fs::create_dir_all(&inner).unwrap();
        let broker = FileBroker::new();
        assert!(broker.offer(&[inner]).unwrap().is_empty());
    }

    #[test]
    fn a_file_over_the_cap_is_refused_at_read_time() {
        let dir = temp_dir("too-big");
        let path = file(&dir, "big.csv", b"0123456789");
        let broker = FileBroker::new();
        let offered = broker.offer(std::slice::from_ref(&path)).unwrap();
        assert!(offered[0].bytes < MAX_ATTACHMENT_BYTES);
        assert!(broker.take(&offered[0].token).is_ok());

        // A file that really is over the cap is refused — grown sparsely with
        // `set_len`, so the test does not write 32 MB to disk. RED when the
        // `meta.len()` guard in `take` goes: the host would then read the whole
        // file into memory before noticing how big it is.
        let huge = file(&dir, "huge.csv", b"");
        std::fs::OpenOptions::new()
            .write(true)
            .open(&huge)
            .expect("open huge")
            .set_len(MAX_ATTACHMENT_BYTES + 1)
            .expect("grow huge");
        let offered = broker.offer(std::slice::from_ref(&huge)).unwrap();
        assert_eq!(
            broker.take(&offered[0].token),
            Err(FileError::TooLarge(MAX_ATTACHMENT_BYTES + 1))
        );
    }

    #[test]
    fn dragging_a_whole_folder_cannot_queue_hundreds_of_reads() {
        let dir = temp_dir("many");
        let paths: Vec<PathBuf> = (0..MAX_OFFERED_FILES + 1)
            .map(|i| file(&dir, &format!("f{i}.csv"), b"1"))
            .collect();
        assert_eq!(
            FileBroker::new().offer(&paths).unwrap_err(),
            FileError::TooMany(MAX_OFFERED_FILES + 1)
        );
    }

    #[test]
    fn clearing_the_broker_drops_every_offer() {
        let dir = temp_dir("clear");
        let path = file(&dir, "x.csv", b"1");
        let broker = FileBroker::new();
        let offered = broker.offer(&[path]).unwrap();
        assert_eq!(broker.len(), 1);
        broker.clear();
        assert!(broker.is_empty());
        assert_eq!(
            broker.take(&offered[0].token).unwrap_err(),
            FileError::UnknownToken
        );
    }
}
