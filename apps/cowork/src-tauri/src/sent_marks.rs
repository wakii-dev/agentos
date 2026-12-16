//! Proof, on this machine's disk, that a file was sent (spec
//! cowork-folder-transfer R-3, R-4, R-5).
//!
//! Written right after the destination answered 2xx and before the job is
//! reported, so a report that never reached the server cannot cause a second
//! send: the repeated job finds the mark and answers success. `file_move` moves
//! nothing without one.
//!
//! One file per transfer, `<app data>/folder-transfers/<transfer_id>.json`,
//! holding the size, the modified time and SHA-256 digests. Never the file's
//! name (it carries an employee's), its folder, or the link.

use std::path::PathBuf;

use serde::{Deserialize, Serialize};

use crate::contracts::{EdgeJobKind, EdgeJobStatus};
use crate::journal::{Journal, JournalError, owner_only, safe_segment, write_atomic};

/// Directory under the app's local data directory.
pub const MARKS_DIR: &str = "folder-transfers";

/// One sent file.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SentMark {
    /// SHA-256 of the file's name.
    pub name_sha256: String,
    pub bytes: u64,
    pub modified_at: u64,
    /// SHA-256 of the content that was sent.
    pub sha256: String,
}

impl SentMark {
    pub fn is_for(&self, name: &str, bytes: u64, modified_at: u64) -> bool {
        self.name_sha256 == crate::jobs::sha256_hex(name.as_bytes())
            && self.bytes == bytes
            && self.modified_at == modified_at
    }
}

/// Where the marks live; unknown until the app says so ([`SentMarks::set_root`]).
#[derive(Default)]
pub struct SentMarks {
    root: std::sync::Mutex<Option<PathBuf>>,
}

impl SentMarks {
    /// The app's local data directory is known: the marks live in their own folder of it.
    pub fn set_data_dir(&self, data_dir: &std::path::Path) {
        self.set_root(data_dir.join(MARKS_DIR));
    }

    pub fn set_root(&self, root: PathBuf) {
        *self.root.lock().expect("sent marks poisoned") = Some(root);
    }

    fn path(&self, transfer_id: &str) -> Result<PathBuf, JournalError> {
        let root = self.root.lock().expect("sent marks poisoned").clone();
        let root = root.ok_or_else(|| JournalError::Path("marks_root_unknown".into()))?;
        Ok(root.join(format!("{}.json", safe_segment(transfer_id)?)))
    }

    /// The mark of a transfer. A mark that cannot be read is an error, never
    /// "not sent": guessing that would send the file again.
    pub fn read(&self, transfer_id: &str) -> Result<Option<SentMark>, JournalError> {
        match std::fs::read(self.path(transfer_id)?) {
            Ok(raw) => serde_json::from_slice(&raw)
                .map(Some)
                .map_err(|err| JournalError::Shape(err.to_string())),
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(err) => Err(JournalError::Unwritable(err.kind().to_string())),
        }
    }

    /// Checked BEFORE a send: a machine that could not keep the mark must not
    /// send, or a lost report would send the file twice.
    pub fn assert_writable(&self, transfer_id: &str) -> Result<(), JournalError> {
        let probe = self.path(transfer_id)?.with_extension("probe");
        write_atomic(&probe, b"{}")?;
        probe.parent().map_or(Ok(()), owner_only)?;
        let _ = std::fs::remove_file(&probe);
        Ok(())
    }

    pub fn write(&self, transfer_id: &str, mark: &SentMark) -> Result<(), JournalError> {
        let raw = serde_json::to_vec(mark).map_err(|e| JournalError::Shape(e.to_string()))?;
        write_atomic(&self.path(transfer_id)?, &raw)
    }

    /// Uploads the previous process finished but never wrote a report for: the mark says the
    /// file arrived, so the owed report is success, not `host_restarted` (which the server
    /// must read as "nobody knows"). Runs before the journal's debts are sent.
    pub fn settle(&self, journal: &Journal) {
        for entry in journal.unfinished() {
            let entry = match entry {
                Ok(entry) => entry,
                Err(err) => {
                    // Read once and gone, so it is said here.
                    crate::edge::observe("journal_entry_unusable", err.code());
                    continue;
                }
            };
            let sent = entry.kind == EdgeJobKind::FileUpload.to_string()
                && entry.report.is_none()
                && entry
                    .transfer_id
                    .as_deref()
                    .is_some_and(|id| matches!(self.read(id), Ok(Some(_))));
            if !sent {
                continue;
            }
            if let Ok(mut job) = entry.to_job() {
                job.status = EdgeJobStatus::Succeeded;
                if let Err(err) = journal.job_finished(&job) {
                    crate::edge::observe("journal_report_unwritable", err.code());
                }
            }
        }
    }
}
