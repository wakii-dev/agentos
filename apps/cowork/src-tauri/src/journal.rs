//! What this machine took, written down before it says `ack`.
//!
//! `ack` on the device channel is a **promise of durability**: the contract says
//! an unacknowledged frame stays in the per-device outbox, so pulling the
//! network cable loses nothing (`contracts/schemas/edge-frame.schema.json` →
//! `EdgeFrameAck`). Until this module existed the host acked a `job` frame that
//! lived only in RAM, so a host that died between the ack and the report left
//! the server holding a `leased` row nobody would ever finish: the run waited
//! for `timeout_at` instead of being told (review finding F-6, ledger TD-0515).
//!
//! What is on disk, and why only this:
//!
//! ```text
//!   <app data>/edge-journal/<device_id>/
//!     ├── seq.json            {"last_in": 42}        ← already-handled mark
//!     └── jobs/
//!         └── ej_9f1c….json   {seq, job_id, run_id, step_id, kind, timeout_at}
//! ```
//!
//! * **No payload, ever.** A job's `payload` carries the presigned upload URL —
//!   a capability someone else could use — plus whatever the step named. The
//!   journal keeps only what a *terminal report* needs (the ids the server
//!   matches on, the kind and the deadline the contract requires), so a stolen
//!   laptop's journal grants nothing. `jobs::aborted` rebuilds the report with
//!   an empty payload, which the gateway and the core both ignore on a report.
//! * **One directory per device.** A machine that is unlinked and re-enrolled
//!   gets a new `device_id` and therefore a new, empty journal — otherwise the
//!   high-water mark of the *previous* registration would make every frame of
//!   the new one look like a duplicate.
//! * **An entry lives until the gateway acks its report** (M4). It is written
//!   when the job is taken, gains the terminal report when the job finishes
//!   ([`Journal::job_finished`] — the payload stripped, like the entry itself),
//!   records the outbound `seq` that report went out on
//!   ([`Journal::report_sent`]), and is deleted only when `ack{seq}` for that
//!   report arrives ([`Journal::report_acked`]). A report the core never took
//!   (socket dropped, core error) is therefore still on disk at the next attach
//!   and is sent again; the server treats a repeated report as a no-op.
//! * **`last_out` is deliberately not persisted.** The server dictates the
//!   outbound resume point in `hello.resume_from` (the gateway sends `0`), so a
//!   remembered outbound counter would be overwritten on the next handshake.
//!
//! Every write is atomic: a temporary file in the same directory, `fsync`, then
//! `rename` over the target (and an `fsync` of the directory on unix, where the
//! rename's own durability needs it). A crash therefore leaves either the old
//! file or the new one — never a half-written entry that would fail to parse on
//! the way back.

use std::fs;
use std::io::Write as _;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::contracts::EdgeJob;
use crate::edge::SeqTracker;

/// Directory the journal owns inside the app data dir.
pub const JOURNAL_DIR: &str = "edge-journal";

/// File holding the durable inbound high-water mark.
const SEQ_FILE: &str = "seq.json";

/// Directory holding one file per job this machine still owes a report for.
const JOBS_DIR: &str = "jobs";

/// Longest id this module will turn into a path segment. Both contract ids
/// (`^dev_[0-9a-f]{8,32}$`, `^ej_[0-9a-f]{8,32}$`) are far shorter.
const MAX_SEGMENT: usize = 64;

/// Failures of the journal. Named by code like the other host errors, so a log
/// line and a `degrade_reason` cannot disagree about the cause.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum JournalError {
    /// An id that may not become a path segment, or a root with no parent.
    #[error("journal_path:{0}")]
    Path(String),
    /// The disk refused the write — no ack may be sent after this.
    #[error("journal_unwritable:{0}")]
    Unwritable(String),
    /// A file that is on disk but is not an entry this build understands.
    #[error("journal_shape:{0}")]
    Shape(String),
}

impl JournalError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::Path(_) => "journal_path",
            Self::Unwritable(_) => "journal_unwritable",
            Self::Shape(_) => "journal_shape",
        }
    }
}

/// An io failure, reduced to its kind: the path is this machine's business and
/// has no place in a support bundle.
fn unwritable(err: std::io::Error) -> JournalError {
    JournalError::Unwritable(err.kind().to_string())
}

/// One job this machine took and has not reported yet.
///
/// The field set is the minimum a terminal report needs: `job_id`/`run_id`/
/// `step_id` are what the server matches on, `kind` and `timeout_at` are
/// required members of the published `EdgeJob`. Nothing else is kept — see the
/// module note on `payload`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JournalEntry {
    /// Inbound channel sequence the job arrived on.
    pub seq: u64,
    pub job_id: String,
    pub run_id: String,
    pub step_id: String,
    /// `EdgeJobKind` in its wire spelling, e.g. `replay_web`.
    pub kind: String,
    /// The job's hard deadline, RFC 3339.
    pub timeout_at: String,
    /// The file a `file_upload` / `file_move` is about, so a restart can look its sent mark
    /// up ([`crate::sent_marks::SentMarks::settle`]). An opaque id, not a name.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub transfer_id: Option<String>,
    /// The terminal report, once the job finished — the generated `EdgeJob`
    /// body with an EMPTY payload. Absent while the job is still running (or
    /// was running when the previous process died).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub report: Option<serde_json::Value>,
    /// Outbound sequence the report last went out on; the gateway's `ack`
    /// names it. Absent until the report is sent on the current connection.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub report_seq: Option<u64>,
}

impl JournalEntry {
    /// Writes down a dispatched job, keeping only the reportable fields.
    pub fn of(seq: u64, job: &EdgeJob) -> Self {
        Self {
            seq,
            job_id: job.job_id.as_str().to_string(),
            run_id: job.run_id.as_str().to_string(),
            step_id: job.step_id.as_str().to_string(),
            kind: job.kind.to_string(),
            timeout_at: job.timeout_at.to_rfc3339(),
            transfer_id: job
                .payload
                .get("transfer_id")
                .and_then(|v| v.as_str())
                .map(str::to_string),
            report: None,
            report_seq: None,
        }
    }

    /// The stored terminal report, if the job finished. An entry whose report
    /// no longer parses is an error, not "unfinished": re-running is not an
    /// option and inventing an outcome would be a wrong answer.
    pub fn finished_report(&self) -> Option<Result<EdgeJob, JournalError>> {
        self.report.as_ref().map(|report| {
            serde_json::from_value(report.clone())
                .map_err(|err| JournalError::Shape(err.to_string()))
        })
    }

    /// Rebuilds the job body a report travels in.
    ///
    /// `payload` is empty and `status` is `leased` — the state the server has
    /// the row in; the caller fills in the outcome ([`crate::jobs::aborted`]).
    /// Goes through the generated type rather than a hand-built JSON object, so
    /// an entry that cannot make a contract-valid job says so here instead of
    /// being refused by the gateway as an unknown frame.
    pub fn to_job(&self) -> Result<EdgeJob, JournalError> {
        serde_json::from_value(serde_json::json!({
            "job_id": self.job_id,
            "run_id": self.run_id,
            "step_id": self.step_id,
            "kind": self.kind,
            "payload": {},
            "status": "leased",
            "timeout_at": self.timeout_at,
        }))
        .map_err(|err| JournalError::Shape(err.to_string()))
    }
}

/// The durable sequence mark, as it is stored.
#[derive(Debug, Clone, Copy, Default, Serialize, Deserialize)]
struct SeqFile {
    last_in: u64,
}

/// One machine's journal, rooted at a directory it owns.
#[derive(Debug, Clone)]
pub struct Journal {
    root: PathBuf,
}

impl Journal {
    /// Opens (creating) a journal at `root`.
    ///
    /// The directory is owner-only: the entries name the runs and steps this
    /// person's machine is working on, which is nobody else's business on a
    /// shared workstation. On unix that is mode 0700 (like the bridge socket's
    /// directory, `transport::prepare_socket_dir`); on Windows it is the ACL the
    /// directory inherits from the user's profile (see `prepare`).
    pub fn open(root: impl Into<PathBuf>) -> Result<Self, JournalError> {
        let root = root.into();
        prepare(&root)?;
        Ok(Self { root })
    }

    /// The journal of one device, under the app's data directory.
    ///
    /// The device id becomes a path segment, so it is checked here rather than
    /// trusted: it arrives from the server, and a value carrying `/` or `..`
    /// would write outside the journal.
    pub fn for_device(app_data_dir: &Path, device_id: &str) -> Result<Self, JournalError> {
        let segment = safe_segment(device_id)?;
        Self::open(app_data_dir.join(JOURNAL_DIR).join(segment))
    }

    /// Where this journal lives. For log lines and tests.
    pub fn root(&self) -> &Path {
        &self.root
    }

    fn job_path(&self, job_id: &str) -> Result<PathBuf, JournalError> {
        Ok(self
            .root
            .join(JOBS_DIR)
            .join(format!("{}.json", safe_segment(job_id)?)))
    }

    /// Records a job this machine is taking, **then** the sequence it came on.
    ///
    /// That order is load-bearing. A crash between the two leaves the job on
    /// disk with a sequence mark that has not moved: the gateway replays the
    /// frame, this host recognises the entry by `job_id` and overwrites it
    /// idempotently. The other order would leave a mark saying "already handled"
    /// for a job that was never written down — the frame would then be dropped
    /// as a duplicate and nobody would ever report it.
    ///
    /// Returns once both writes are `fsync`ed. Only then may the caller `ack`.
    pub fn take_job(&self, seq: u64, job: &EdgeJob) -> Result<(), JournalError> {
        // Re-asserted on every write rather than only in `open`: `forget` (a
        // revoke) removes the directory, and `write_atomic` would otherwise
        // recreate it with default permissions.
        prepare(&self.root)?;
        self.write_entry(&JournalEntry::of(seq, job))?;
        self.take_seq(seq)
    }

    /// Records a sequence that carries no job (a policy push, an approval
    /// result): there is nothing to finish, only something not to handle twice.
    pub fn take_seq(&self, seq: u64) -> Result<(), JournalError> {
        prepare(&self.root)?;
        if seq <= self.read_seq().last_in {
            // Already at or beyond this mark — a duplicate frame. Writing would
            // move the mark backwards on a replayed frame.
            return Ok(());
        }
        let body = serde_json::to_vec(&SeqFile { last_in: seq })
            .map_err(|err| JournalError::Shape(err.to_string()))?;
        write_atomic(&self.root.join(SEQ_FILE), &body)
    }

    /// Forgets one job outright. Used for an entry this build cannot turn into
    /// a report, and by [`Self::report_acked`] once the gateway took it.
    pub fn job_reported(&self, job_id: &str) -> Result<(), JournalError> {
        match fs::remove_file(self.job_path(job_id)?) {
            Ok(()) => Ok(()),
            // Already gone: two reports for one job (a duplicate frame) is not a
            // failure of the journal.
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(()),
            Err(err) => Err(unwritable(err)),
        }
    }

    /// Records a job's terminal report, durably, **before** it is sent.
    ///
    /// The payload is cleared first: the report body is the dispatched job with
    /// an outcome, and the dispatched payload carries the presigned upload URL.
    /// An entry that does not exist (the job was never journaled) is created
    /// from the report itself, so the outcome is still owed.
    pub fn job_finished(&self, report: &EdgeJob) -> Result<(), JournalError> {
        prepare(&self.root)?;
        let job_id = report.job_id.as_str();
        let mut entry = match read_entry(&self.job_path(job_id)?) {
            Ok(entry) => entry,
            Err(_) => JournalEntry::of(0, report),
        };
        let mut body = report.clone();
        body.payload = serde_json::Map::new();
        entry.report =
            Some(serde_json::to_value(&body).map_err(|err| JournalError::Shape(err.to_string()))?);
        entry.report_seq = None;
        self.write_entry(&entry)
    }

    /// Records the outbound sequence a stored report just went out on, so the
    /// gateway's `ack{seq}` can be matched to it.
    pub fn report_sent(&self, job_id: &str, seq: u64) -> Result<(), JournalError> {
        let mut entry = read_entry(&self.job_path(job_id)?)?;
        entry.report_seq = Some(seq);
        self.write_entry(&entry)
    }

    /// The gateway acked outbound `seq`: the report it carried is durably with
    /// the server, so the entry goes. Returns the job it settled, if any — an
    /// ack for a sequence that carried no stored report is ordinary.
    pub fn report_acked(&self, seq: u64) -> Result<Option<String>, JournalError> {
        for entry in self.unfinished().into_iter().flatten() {
            if entry.report_seq == Some(seq) {
                self.job_reported(&entry.job_id)?;
                return Ok(Some(entry.job_id));
            }
        }
        Ok(None)
    }

    /// The entry for one job, if this machine still holds one.
    pub fn entry(&self, job_id: &str) -> Option<JournalEntry> {
        read_entry(&self.job_path(job_id).ok()?).ok()
    }

    fn write_entry(&self, entry: &JournalEntry) -> Result<(), JournalError> {
        let body = serde_json::to_vec(entry).map_err(|err| JournalError::Shape(err.to_string()))?;
        write_atomic(&self.job_path(&entry.job_id)?, &body)
    }

    /// Jobs this machine took and never reported, oldest sequence first.
    ///
    /// A file that does not parse is **returned as an error**, not skipped: a
    /// silently ignored entry is a job nobody will ever report, which is exactly
    /// the state this module removes. It is also **deleted here**, because it can
    /// never become a report — leaving it would make every later attach retry
    /// something this build cannot describe, and the directory would grow without
    /// bound (the module note says it cannot). The error still comes back so the
    /// caller says it out loud exactly once.
    ///
    /// Only an unparseable file is dropped. A read that *failed* (permissions,
    /// EIO) is left alone: it may be readable on the next attach, and throwing
    /// away an entry somebody is owed a report for would be the very bug this
    /// module exists to remove.
    pub fn unfinished(&self) -> Vec<Result<JournalEntry, JournalError>> {
        let mut found: Vec<Result<JournalEntry, JournalError>> = Vec::new();
        let Ok(listing) = fs::read_dir(self.root.join(JOBS_DIR)) else {
            return found;
        };
        for item in listing.flatten() {
            let path = item.path();
            if path.extension().and_then(|e| e.to_str()) != Some("json") {
                // A temporary file from a write that was interrupted. It carries
                // no promise: the entry it would have become was never acked.
                continue;
            }
            let entry = read_entry(&path);
            if matches!(entry, Err(JournalError::Shape(_))) {
                // Best effort: a directory that happens to end in `.json` reads
                // as `Unwritable`, so it never reaches this line.
                let _ = fs::remove_file(&path);
            }
            found.push(entry);
        }
        found.sort_by_key(|entry| match entry {
            Ok(entry) => (0u8, entry.seq),
            // Unusable entries last, so the usable reports go out first.
            Err(_) => (1, 0),
        });
        found
    }

    /// The sequence mark that survived the last run.
    ///
    /// `last_out` is always zero — the server decides the outbound resume point
    /// (see the module note), so remembering one here would be a value nothing
    /// reads.
    pub fn seq(&self) -> SeqTracker {
        SeqTracker {
            last_in: self.read_seq().last_in,
            last_out: 0,
        }
    }

    fn read_seq(&self) -> SeqFile {
        fs::read(self.root.join(SEQ_FILE))
            .ok()
            .and_then(|raw| serde_json::from_slice::<SeqFile>(&raw).ok())
            // An unreadable mark reads as zero: the gateway then replays frames
            // this host may have already handled, which the duplicate rule
            // absorbs. Guessing a non-zero mark could skip a job instead.
            .unwrap_or_default()
    }

    /// Wipes this device's journal.
    ///
    /// Called when the credential dies (`revoke`): the core refuses a report
    /// from a machine that is no longer active, so the entries can never be
    /// settled, and a revoked machine should not keep a record of the work it
    /// was doing (ADR-0066 §5).
    pub fn forget(&self) -> Result<(), JournalError> {
        match fs::remove_dir_all(&self.root) {
            Ok(()) => Ok(()),
            Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(()),
            Err(err) => Err(unwritable(err)),
        }
    }
}

fn read_entry(path: &Path) -> Result<JournalEntry, JournalError> {
    let raw = fs::read(path).map_err(unwritable)?;
    serde_json::from_slice(&raw).map_err(|err| JournalError::Shape(err.to_string()))
}

/// Owner-only on unix; see [`prepare`] for Windows.
pub(crate) fn owner_only(dir: &Path) -> Result<(), JournalError> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt as _;
        fs::set_permissions(dir, fs::Permissions::from_mode(0o700)).map_err(unwritable)?;
    }
    let _ = dir;
    Ok(())
}

/// Creates the journal's two directories and makes the root owner-only.
///
/// Idempotent, and cheap enough to run before every write: a job frame arrives
/// seconds apart at worst, and the alternative is a directory that silently
/// comes back with default permissions after a wipe.
fn prepare(root: &Path) -> Result<(), JournalError> {
    fs::create_dir_all(root.join(JOBS_DIR)).map_err(unwritable)?;
    owner_only(root)?;
    // Windows: no mode to set, and none needed. The journal lives under
    // `%LOCALAPPDATA%`, whose inherited ACL grants the user, SYSTEM and
    // Administrators only — the same audience 0700 leaves on unix (an
    // administrator can read either). Writing an explicit DACL here would only
    // duplicate that, and break inheritance for an IT policy that tightens it.
    // Pinned by `the_journal_directory_inherits_the_profile_acl_on_windows`.
    Ok(())
}

/// An id that is safe to use as one path segment.
///
/// Stricter than [`crate::http::safe_id`] on purpose: that one guards a URL
/// path, where `.` and `:` are ordinary, while here `:` names an alternate data
/// stream on Windows and a leading `.` hides the file. Only the shape the
/// contract ids actually have is accepted.
pub(crate) fn safe_segment(id: &str) -> Result<String, JournalError> {
    if id.is_empty() || id.len() > MAX_SEGMENT {
        return Err(JournalError::Path("segment_length".into()));
    }
    let ok = id
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'));
    if !ok {
        return Err(JournalError::Path("segment_charset".into()));
    }
    Ok(id.to_string())
}

/// Writes `bytes` to `path` so that a crash leaves either the old file or the
/// new one.
///
/// Temp file in the same directory (a rename across filesystems is not atomic),
/// `fsync` of the data **before** the rename (otherwise the rename can land
/// while the bytes have not), then the rename, then an `fsync` of the directory
/// on unix so the rename itself survives a power cut. `fs::rename` replaces the
/// target on every platform this host builds for, including Windows.
pub(crate) fn write_atomic(path: &Path, bytes: &[u8]) -> Result<(), JournalError> {
    let parent = path
        .parent()
        .ok_or_else(|| JournalError::Path("no_parent".into()))?;
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or_else(|| JournalError::Path("no_name".into()))?;
    fs::create_dir_all(parent).map_err(unwritable)?;
    // The pid is in the temp name so a second process (the app being reopened
    // while the previous one is still dying) cannot scribble on this write.
    let temp = parent.join(format!(".{name}.{}.tmp", std::process::id()));
    let mut file = fs::File::create(&temp).map_err(unwritable)?;
    let written = file.write_all(bytes).and_then(|()| file.sync_all());
    drop(file);
    if let Err(err) = written {
        let _ = fs::remove_file(&temp);
        return Err(unwritable(err));
    }
    if let Err(err) = fs::rename(&temp, path) {
        let _ = fs::remove_file(&temp);
        return Err(unwritable(err));
    }
    // Best effort, and unix only: a directory cannot be opened as a file on
    // Windows, where the rename is journalled by the filesystem anyway.
    #[cfg(unix)]
    if let Ok(dir) = fs::File::open(parent) {
        let _ = dir.sync_all();
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A journal in a directory of this test's own, like `enforcer.rs` does.
    fn journal(label: &str) -> Journal {
        let root = std::env::temp_dir().join(format!(
            "cowork-journal-{label}-{}-{:?}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or_default()
        ));
        let _ = fs::remove_dir_all(&root);
        Journal::open(&root).expect("a fresh journal")
    }

    pub(crate) fn job(job_id: &str, payload: serde_json::Value) -> EdgeJob {
        serde_json::from_value(serde_json::json!({
            "job_id": job_id,
            "run_id": "run_2026w42_0137",
            "step_id": "download-bang-ke",
            "kind": "replay_web",
            "payload": payload,
            "status": "leased",
            "timeout_at": "2026-10-17T09:00:00Z",
        }))
        .expect("fixture job")
    }

    #[test]
    fn a_job_is_on_disk_before_anything_else_happens() {
        let journal = journal("taken");
        let dispatched = job("ej_9f1c2d3e4a5b", serde_json::json!({ "level": 1 }));

        journal.take_job(7, &dispatched).expect("take");

        let entries = journal.unfinished();
        assert_eq!(entries.len(), 1);
        let entry = entries[0].as_ref().expect("a readable entry");
        assert_eq!(entry.seq, 7);
        assert_eq!(entry.job_id, "ej_9f1c2d3e4a5b");
        assert_eq!(entry.run_id, "run_2026w42_0137");
        assert_eq!(entry.step_id, "download-bang-ke");
        assert_eq!(entry.kind, "replay_web");
        // And the mark moved with it.
        assert_eq!(journal.seq().last_in, 7);
    }

    #[test]
    fn reopening_after_a_crash_finds_the_job_that_was_never_reported() {
        // RED when the journal stops being durable (an in-memory map, a file
        // written without fsync-then-rename): the second `Journal` is a fresh
        // process reading the same directory, which is exactly what reopening
        // the app after a kill does.
        let first = journal("crash");
        let root = first.root().to_path_buf();
        first
            .take_job(3, &job("ej_abc123def456", serde_json::json!({})))
            .expect("take");
        drop(first); // the process dies here, mid-job: no report was ever sent

        let reopened = Journal::open(&root).expect("reopen");
        let entries = reopened.unfinished();
        assert_eq!(entries.len(), 1, "the job must survive the restart");
        let entry = entries[0].as_ref().expect("a readable entry");
        assert_eq!(entry.job_id, "ej_abc123def456");
        // It rebuilds into a contract-valid job, so a report can travel.
        let rebuilt = entry.to_job().expect("a contract job");
        assert_eq!(rebuilt.job_id.as_str(), "ej_abc123def456");
        assert_eq!(rebuilt.run_id.as_str(), "run_2026w42_0137");
    }

    #[test]
    fn a_sequence_already_handled_is_not_handled_again_after_a_restart() {
        // RED when the mark is not persisted: `SeqTracker` starts at zero on a
        // fresh process, every replayed frame looks new, and a job the previous
        // run already finished would run a second time.
        let first = journal("seq");
        let root = first.root().to_path_buf();
        first.take_seq(11).expect("take");
        first.take_seq(12).expect("take");
        drop(first);

        let reopened = Journal::open(&root).expect("reopen");
        let mut seq = reopened.seq();
        assert_eq!(seq.last_in, 12);
        assert!(!seq.accept_in(12), "the same sequence is a duplicate");
        assert!(!seq.accept_in(5), "an older sequence is a duplicate");
        assert!(seq.accept_in(13), "a newer one is not");

        // A replayed (lower) sequence must not drag the mark backwards.
        reopened.take_seq(4).expect("take");
        assert_eq!(reopened.seq().last_in, 12);
    }

    #[test]
    fn the_journal_never_holds_the_presigned_url_or_anything_else_from_the_payload() {
        // RED when the whole job body starts being written down. `payload.upload`
        // is a capability: anyone holding that URL can write to the tenant's
        // object store until it expires. The journal is a plain file on a laptop.
        let journal = journal("secret");
        let dispatched = job(
            "ej_0011223344",
            serde_json::json!({
                "upload": {
                    "url": "https://minio.agentos.test/b/out.xlsx?X-Amz-Signature=deadbeef",
                    "object_key": "runs/run_1/out.xlsx",
                },
                "origin": "https://hoadondientu.gdt.gov.vn",
                "steps": [{ "seq": 0, "action": "navigate", "url": "https://x.test/" }],
            }),
        );

        journal.take_job(1, &dispatched).expect("take");

        let on_disk = fs::read_to_string(journal.job_path("ej_0011223344").unwrap()).unwrap();
        for forbidden in [
            "X-Amz-Signature",
            "deadbeef",
            "hoadondientu",
            "navigate",
            "upload",
        ] {
            assert!(
                !on_disk.contains(forbidden),
                "{forbidden} must not reach the disk: {on_disk}"
            );
        }
        // What it does keep is what a report needs, and the rebuilt payload is
        // empty rather than invented.
        let rebuilt = read_entry(&journal.job_path("ej_0011223344").unwrap())
            .unwrap()
            .to_job()
            .unwrap();
        assert!(rebuilt.payload.is_empty(), "{:?}", rebuilt.payload);
    }

    #[test]
    fn a_reported_job_is_forgotten_so_it_is_not_reported_twice() {
        let journal = journal("reported");
        journal
            .take_job(1, &job("ej_111111111111", serde_json::json!({})))
            .expect("take");
        journal
            .take_job(2, &job("ej_222222222222", serde_json::json!({})))
            .expect("take");

        journal.job_reported("ej_111111111111").expect("forget");

        let left: Vec<String> = journal
            .unfinished()
            .into_iter()
            .map(|entry| entry.expect("readable").job_id)
            .collect();
        assert_eq!(left, vec!["ej_222222222222".to_string()]);
        // Forgetting twice is ordinary, not a failure.
        journal.job_reported("ej_111111111111").expect("idempotent");
        // The sequence mark is untouched: the frame was still handled.
        assert_eq!(journal.seq().last_in, 2);
    }

    #[test]
    fn a_finished_job_stays_on_disk_until_the_gateway_acks_its_report() {
        // M4. RED when the entry is dropped as soon as the report is written or
        // sent: a report the core never took (socket closed, core error) is
        // then lost, and the run waits for `timeout_at` again.
        let journal = journal("acked");
        let dispatched = job(
            "ej_777777777777",
            serde_json::json!({ "upload": { "url": "https://m.test/x?X-Amz-Signature=s" } }),
        );
        journal.take_job(3, &dispatched).expect("take");
        let mut report = dispatched.clone();
        report.status = crate::contracts::EdgeJobStatus::Succeeded;
        journal.job_finished(&report).expect("finished");

        let entry = journal.entry("ej_777777777777").expect("still owed");
        let stored = entry.finished_report().expect("a report").expect("parses");
        assert_eq!(stored.status, crate::contracts::EdgeJobStatus::Succeeded);
        assert!(stored.payload.is_empty(), "no presigned URL on disk");
        assert!(
            !fs::read_to_string(journal.job_path("ej_777777777777").unwrap())
                .unwrap()
                .contains("X-Amz-Signature")
        );

        journal.report_sent("ej_777777777777", 12).expect("sent");
        // An ack for some other sequence settles nothing.
        assert_eq!(journal.report_acked(11).unwrap(), None);
        assert!(journal.entry("ej_777777777777").is_some());
        // The ack for the report's own sequence does.
        assert_eq!(
            journal.report_acked(12).unwrap().as_deref(),
            Some("ej_777777777777")
        );
        assert!(journal.unfinished().is_empty());
    }

    #[test]
    fn two_registrations_of_one_machine_do_not_share_a_journal() {
        // RED when the journal is not per-device: the old registration's mark
        // (say 42) would make every frame of the re-enrolled machine — whose
        // gateway counter restarts at 1 — look like a duplicate, and the laptop
        // would quietly do nothing at all.
        let base = std::env::temp_dir().join(format!("cowork-journal-dev-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        let first = Journal::for_device(&base, "dev_7c4ab9e1").expect("first device");
        first.take_seq(42).expect("take");

        let second = Journal::for_device(&base, "dev_1a2b3c4d").expect("re-enrolled");
        assert_eq!(second.seq().last_in, 0);
        assert_eq!(first.seq().last_in, 42, "the first one is untouched");
        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn an_id_that_would_escape_the_journal_directory_is_refused() {
        let base = std::env::temp_dir().join("cowork-journal-escape");
        for hostile in [
            "../../etc",
            "dev_7c4ab9e1/../..",
            "dev/7c4ab9e1",
            ".hidden",
            "C:dev",
            "",
            &"d".repeat(MAX_SEGMENT + 1),
        ] {
            let err = Journal::for_device(&base, hostile)
                .expect_err(&format!("{hostile:?} must not become a path"));
            assert_eq!(err.code(), "journal_path", "{hostile:?}");
        }
        // The real shapes are accepted.
        for ok in ["dev_7c4ab9e1", "dev_0123456789abcdef0123456789abcdef"] {
            assert!(safe_segment(ok).is_ok(), "{ok}");
        }
    }

    #[test]
    fn a_write_the_disk_refuses_is_an_error_and_not_a_silent_success() {
        // The one thing the ack contract cannot survive is a write that failed
        // and said nothing. A directory where the entry file must go makes
        // `File::create` fail on every platform.
        let journal = journal("unwritable");
        let blocked = journal.job_path("ej_999999999999").unwrap();
        fs::create_dir_all(&blocked).expect("block the entry path");

        let err = journal
            .take_job(5, &job("ej_999999999999", serde_json::json!({})))
            .expect_err("a refused write must be reported");

        assert_eq!(err.code(), "journal_unwritable");
        // And the sequence mark did NOT move: nothing was taken, so nothing may
        // look handled.
        assert_eq!(journal.seq().last_in, 0);
    }

    #[test]
    fn a_half_written_entry_is_never_read_as_a_job() {
        // A crash during a write leaves the temp file behind. It must not be
        // read as an entry (it would be truncated JSON) and must not be
        // reported as unusable either — nothing was ever acked for it.
        let journal = journal("partial");
        let temp = journal
            .root()
            .join(JOBS_DIR)
            .join(".ej_123456789012.json.1234.tmp");
        fs::write(&temp, b"{\"seq\": 4, \"job_i").expect("write a torn file");

        assert!(journal.unfinished().is_empty());

        // A *complete* file that is not an entry IS surfaced, so it can be
        // logged and dropped rather than blocking every attach forever.
        fs::write(
            journal.root().join(JOBS_DIR).join("ej_123456789012.json"),
            b"{\"not\": \"an entry\"}",
        )
        .expect("write a broken entry");
        let entries = journal.unfinished();
        assert_eq!(entries.len(), 1);
        assert_eq!(
            entries[0].as_ref().unwrap_err().code(),
            "journal_shape",
            "a file that is not an entry must be named, not skipped"
        );
    }

    #[test]
    fn a_file_that_is_not_an_entry_is_only_surfaced_once() {
        // RED when `unfinished` stops removing an unparseable file: the second
        // scan still reports it, so EVERY attach from then on logs
        // `journal_entry_unusable` for a job it can never describe, and the jobs
        // directory grows for the life of the install. Only the unparseable kind
        // is dropped — a read that merely failed must survive to the next attach.
        let journal = journal("unusable-once");
        let path = journal.root().join(JOBS_DIR).join("ej_444444444444.json");
        fs::write(&path, b"{\"not\": \"an entry\"}").expect("write a broken entry");

        let first = journal.unfinished();
        assert_eq!(first.len(), 1, "the broken file must be named, not skipped");
        assert_eq!(first[0].as_ref().unwrap_err().code(), "journal_shape");

        assert!(!path.exists(), "an unusable entry must not be left behind");
        assert!(
            journal.unfinished().is_empty(),
            "a second attach must have nothing left to complain about"
        );
    }

    #[test]
    fn unfinished_jobs_come_back_in_the_order_they_arrived() {
        let journal = journal("order");
        for (seq, id) in [
            (9u64, "ej_aaaaaaaaaaaa"),
            (2, "ej_bbbbbbbbbbbb"),
            (5, "ej_cccccccccccc"),
        ] {
            journal
                .take_job(seq, &job(id, serde_json::json!({})))
                .expect("take");
        }
        let seqs: Vec<u64> = journal
            .unfinished()
            .into_iter()
            .map(|entry| entry.expect("readable").seq)
            .collect();
        assert_eq!(seqs, vec![2, 5, 9]);
    }

    #[test]
    fn a_revoked_machine_keeps_no_record_of_the_work_it_was_doing() {
        let journal = journal("forget");
        journal
            .take_job(1, &job("ej_444444444444", serde_json::json!({})))
            .expect("take");

        journal.forget().expect("wipe");

        assert!(!journal.root().exists());
        assert!(journal.unfinished().is_empty());
        assert_eq!(journal.seq().last_in, 0);
        // Wiping twice is ordinary.
        journal.forget().expect("idempotent");
    }

    #[cfg(unix)]
    #[test]
    fn the_journal_directory_is_owner_only_even_after_it_has_been_wiped() {
        use std::os::unix::fs::PermissionsExt as _;
        let journal = journal("mode");
        let mode = || fs::metadata(journal.root()).unwrap().permissions().mode() & 0o777;
        // RED when the directory is created with default permissions: another
        // local account could read which runs this person's machine is serving.
        assert_eq!(mode(), 0o700);

        // And after a revoke wiped it, the next write must not bring it back
        // world-readable — which is what happens if the mode is only applied in
        // `open` and `write_atomic` recreates the path.
        journal.forget().expect("wipe");
        journal
            .take_job(1, &job("ej_555555555555", serde_json::json!({})))
            .expect("take");
        assert_eq!(mode(), 0o700);
    }

    #[test]
    fn an_atomic_write_replaces_the_previous_contents_and_leaves_no_temp_file() {
        let journal = journal("atomic");
        let path = journal.root().join("value.json");
        write_atomic(&path, b"{\"a\":1}").expect("first write");
        write_atomic(&path, b"{\"b\":2}").expect("second write");

        assert_eq!(fs::read_to_string(&path).unwrap(), "{\"b\":2}");
        let leftovers: Vec<PathBuf> = fs::read_dir(journal.root())
            .unwrap()
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.to_string_lossy().contains(".tmp"))
            .collect();
        assert!(leftovers.is_empty(), "{leftovers:?}");
    }

    #[cfg(windows)]
    #[test]
    fn the_journal_directory_inherits_the_profile_acl_on_windows() {
        // The Windows counterpart of the 0700 test: every ACE on the journal
        // directory is inherited (nothing this code wrote), and none grants a
        // group wider than the owner's — Everyone, Users, Authenticated Users.
        // RED when `prepare` starts writing its own DACL (explicit ACEs) or a
        // wider one; the location itself is supervisor::open_journal's
        // app_local_data_dir, under the profile like this test's temp dir.
        let journal = journal("acl");
        let aces = dacl(journal.root());
        assert!(!aces.is_empty(), "a directory with no ACE is unreadable");
        for (sid, flags) in &aces {
            assert_ne!(flags & INHERITED_ACE as u8, 0, "explicit ACE for {sid}");
            for wide in ["S-1-1-0", "S-1-5-32-545", "S-1-5-11"] {
                assert_ne!(sid, wide, "the journal must not be readable by {wide}");
            }
        }
        // The wipe-and-recreate path keeps the same answer.
        journal.forget().expect("wipe");
        journal
            .take_job(1, &job("ej_666666666666", serde_json::json!({})))
            .expect("take");
        assert_eq!(dacl(journal.root()), aces);
    }

    #[cfg(windows)]
    use windows_sys::Win32::Security::INHERITED_ACE;

    /// `(SID, AceFlags)` of every ACE in the DACL of `path`.
    #[cfg(windows)]
    fn dacl(path: &Path) -> Vec<(String, u8)> {
        use std::os::windows::ffi::OsStrExt as _;
        use windows_sys::Win32::Foundation::LocalFree;
        use windows_sys::Win32::Security::Authorization::{
            ConvertSidToStringSidW, GetNamedSecurityInfoW, SE_FILE_OBJECT,
        };
        use windows_sys::Win32::Security::{
            ACCESS_ALLOWED_ACE, ACL, ACL_SIZE_INFORMATION, AclSizeInformation,
            DACL_SECURITY_INFORMATION, GetAce, GetAclInformation, PSECURITY_DESCRIPTOR,
        };
        let wide: Vec<u16> = path.as_os_str().encode_wide().chain([0]).collect();
        let mut out = Vec::new();
        // SAFETY: test-only reads of the descriptor GetNamedSecurityInfoW
        // returns, freed with LocalFree. Every ACE type starts with the same
        // header + mask + SID layout as ACCESS_ALLOWED_ACE.
        unsafe {
            let mut list: *mut ACL = std::ptr::null_mut();
            let mut descriptor: PSECURITY_DESCRIPTOR = std::ptr::null_mut();
            let status = GetNamedSecurityInfoW(
                wide.as_ptr(),
                SE_FILE_OBJECT,
                DACL_SECURITY_INFORMATION,
                std::ptr::null_mut(),
                std::ptr::null_mut(),
                &mut list,
                std::ptr::null_mut(),
                &mut descriptor,
            );
            assert_eq!(status, 0, "GetNamedSecurityInfoW");
            assert!(!list.is_null(), "a NULL DACL grants everyone");
            let mut info = ACL_SIZE_INFORMATION::default();
            let size = std::mem::size_of::<ACL_SIZE_INFORMATION>() as u32;
            let info_ptr = (&mut info as *mut ACL_SIZE_INFORMATION).cast();
            assert_ne!(
                GetAclInformation(list, info_ptr, size, AclSizeInformation),
                0
            );
            for index in 0..info.AceCount {
                let mut ace: *mut std::ffi::c_void = std::ptr::null_mut();
                assert_ne!(GetAce(list, index, &mut ace), 0);
                let ace = &*(ace as *const ACCESS_ALLOWED_ACE);
                let sid = (&ace.SidStart as *const u32).cast_mut().cast();
                let mut text: *mut u16 = std::ptr::null_mut();
                assert_ne!(ConvertSidToStringSidW(sid, &mut text), 0);
                let len = (0..).take_while(|&i| *text.add(i) != 0).count();
                let sid = String::from_utf16(std::slice::from_raw_parts(text, len)).unwrap();
                LocalFree(text.cast());
                out.push((sid, ace.Header.AceFlags));
            }
            LocalFree(descriptor);
        }
        out
    }
}
