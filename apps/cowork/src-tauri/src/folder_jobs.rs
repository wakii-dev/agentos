//! The three folder kinds (spec cowork-folder-transfer R-1, R-3, R-4, R-5).
//!
//! | kind | does | never |
//! |---|---|---|
//! | `file_list` | names, sizes, modified times directly inside the folder | opens a file, enters a subfolder |
//! | `file_upload` | one named file → PUT or signed form to the declared host | follows a redirect, sends a changed or over-size file, logs the link |
//! | `file_move` | a file with a [`SentMark`] → the done subfolder | renames, deletes, replaces, moves an unsent file |
//!
//! A failed file is `error` with a bounded code, so the batch goes on with the
//! next one. `upload_unknown` is the one code that means "it may have arrived":
//! the server marks that file for a person to check and never sends it again by
//! itself.

use std::future::Future;
use std::path::Path;
use std::time::{Duration, UNIX_EPOCH};

use crate::contracts::schemas::{EdgeJobFileList, EdgeJobFileMove, EdgeJobFileUpload};
use crate::contracts::{EdgeJob, EdgeJobKind};
use crate::enforcer::GRANT_MISS;
use crate::folder_scope::{self, PAYLOAD_INVALID};
use crate::http::CoreClient;
use crate::jobs::{self, Outcome};
use crate::runtime::DeviceRuntime;
use crate::sent_marks::SentMark;

mod external_upload;
mod move_exclusive;
use external_upload::{PutAnswer, UploadLink, send_external};
use move_exclusive::rename_no_replace;

/// The feature a folder job needs the server to know.
pub const FEATURE: &str = "folder_transfer";
/// Everything this build announces. `folder_transfer_form`: it sends a signed
/// form, and reads `upload_hosts` entries that carry a path (D-29).
pub const FEATURES: [&str; 2] = [FEATURE, "folder_transfer_form"];
/// Most files one listing carries (contract `EdgeJobFileListing.files`).
pub const MAX_FILES: usize = 5000;
/// Longest a job waits for the pack that first carries its folder.
const PACK_WAIT: Duration = Duration::from_secs(60);
const PACK_POLL: Duration = Duration::from_millis(250);

const TOO_LARGE: &str = "too_large";
const FILE_CHANGED: &str = "file_changed";
const FILE_UNREADABLE: &str = "file_unreadable";
const MARK_UNAVAILABLE: &str = "sent_mark_unavailable";
/// The request left this machine and no answer came back.
pub const UPLOAD_UNKNOWN: &str = "upload_unknown";

/// Waits, briefly, for the pack the job names. The folder was granted seconds
/// ago and its pack travels on its own frame; still older after the wait, the
/// enforcer answers `grant_miss` and the person picks again.
pub async fn wait_for_pack(runtime: &DeviceRuntime, job: &EdgeJob) {
    if job.kind != EdgeJobKind::FileList {
        return;
    }
    let Some(wanted) = job.payload.get("policy_version").and_then(|v| v.as_u64()) else {
        return;
    };
    let deadline = tokio::time::Instant::now() + PACK_WAIT;
    while runtime.status().policy_version.unwrap_or(0) < wanted
        && tokio::time::Instant::now() < deadline
    {
        tokio::time::sleep(PACK_POLL).await;
    }
}

/// Runs a folder job the enforcer allowed.
pub async fn run(runtime: &DeviceRuntime, core: &CoreClient, job: &EdgeJob) -> Outcome {
    let outcome = match job.kind {
        EdgeJobKind::FileList => list(runtime, core, job).await,
        EdgeJobKind::FileUpload => {
            upload_with(runtime, job, |link, body| send_external(core, link, body)).await
        }
        EdgeJobKind::FileMove => move_sent(runtime, job).await,
        _ => Outcome::degraded(jobs::UNSUPPORTED_KIND),
    };
    // A code only: never a name, a folder or the link.
    if let Some(error) = outcome.error.as_deref() {
        crate::edge::observe("folder_job_failed", error);
    }
    outcome
}

// ── list ────────────────────────────────────────────────────────────────────

async fn list(runtime: &DeviceRuntime, core: &CoreClient, job: &EdgeJob) -> Outcome {
    let Ok(payload) = folder_scope::read_payload::<EdgeJobFileList>(job) else {
        return Outcome::failed(PAYLOAD_INVALID);
    };
    let root = match runtime.granted_root(&payload.grant_id) {
        Ok((root, _)) => root,
        Err(reason) => return Outcome::degraded(reason),
    };
    let target = match jobs::upload_target(job) {
        Ok(target) => target,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    let grant_id = payload.grant_id.to_string();
    let listed = tokio::task::spawn_blocking(move || listing(&root, &grant_id)).await;
    let body = match listed {
        Ok(Ok(listing)) => listing.to_string().into_bytes(),
        // The person can end these by picking another folder, so the job waits for one.
        Ok(Err(code)) => return Outcome::degraded(code),
        Err(_) => return Outcome::degraded("folder_unreadable"),
    };
    let reference = match jobs::result_ref(&target, &body) {
        Ok(reference) => reference,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    match core
        .put_bytes("edge.listing", &target.url, body, &target.content_type)
        .await
    {
        Ok(()) => Outcome::success(reference),
        Err(err) => Outcome::failed(format!("upload:{}", err.code())),
    }
}

/// The `EdgeJobFileListing` of a folder, sorted by name. Metadata only. Any
/// entry that cannot be read fails the listing: a short count would look like a
/// complete one.
pub fn listing(root: &Path, grant_id: &str) -> Result<serde_json::Value, &'static str> {
    const UNREADABLE: &str = "folder_unreadable";
    let (mut files, mut hidden, mut dirs) = (Vec::new(), 0u64, 0u64);
    for entry in std::fs::read_dir(root).map_err(|_| UNREADABLE)? {
        let entry = entry.map_err(|_| UNREADABLE)?;
        // `DirEntry::metadata` does not follow a link.
        let meta = entry.metadata().map_err(|_| UNREADABLE)?;
        let name = entry.file_name();
        if meta.is_dir() {
            dirs += 1;
            continue;
        }
        if !meta.is_file() || is_system_file(&name.to_string_lossy(), &meta) {
            hidden += 1;
            continue;
        }
        let name = name
            .into_string()
            .ok()
            .filter(|n| folder_scope::plain_name(n).is_ok() && n.chars().count() <= 255)
            .ok_or("file_name_unreadable")?;
        if files.len() == MAX_FILES {
            return Err("too_many_files");
        }
        files.push((name, meta.len(), modified_ms(&meta)));
    }
    files.sort();
    Ok(serde_json::json!({
        "grant_id": grant_id,
        "count": files.len(),
        "skipped_hidden": hidden,
        "skipped_dirs": dirs,
        "files": files.iter().map(|(name, bytes, modified_at)| serde_json::json!({
            "name": name, "bytes": bytes, "modified_at": modified_at,
        })).collect::<Vec<_>>(),
    }))
}

/// Files nobody put there on purpose: hidden ones, the desktop's own, and the
/// lock file an open Office document leaves (`~$…`).
fn is_system_file(name: &str, meta: &std::fs::Metadata) -> bool {
    let lower = name.to_lowercase();
    if name.starts_with('.') || name.starts_with("~$") {
        return true;
    }
    // `Icon\r` is the Finder's custom folder icon.
    if matches!(lower.as_str(), "thumbs.db" | "desktop.ini" | "icon\r") {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt as _;
        // FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM
        if meta.file_attributes() & 0x6 != 0 {
            return true;
        }
    }
    let _ = meta;
    false
}

fn modified_ms(meta: &std::fs::Metadata) -> u64 {
    meta.modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .and_then(|d| u64::try_from(d.as_millis()).ok())
        .unwrap_or(0)
}

// ── upload ──────────────────────────────────────────────────────────────────

/// `file_upload`, with the network call injected (tests never leave the machine).
async fn upload_with<F, Fut>(runtime: &DeviceRuntime, job: &EdgeJob, send: F) -> Outcome
where
    F: FnOnce(UploadLink, Vec<u8>) -> Fut,
    Fut: Future<Output = PutAnswer>,
{
    let Ok(payload) = folder_scope::read_payload::<EdgeJobFileUpload>(job) else {
        return Outcome::failed(PAYLOAD_INVALID);
    };
    let marks = runtime.sent_marks();
    let transfer_id = payload.transfer_id.as_str();
    let name = payload.name.as_str();
    match marks.read(transfer_id) {
        // Sent before; the report was lost. Say so again, send nothing.
        Ok(Some(mark)) if mark.is_for(name, payload.bytes, payload.modified_at) => {
            return Outcome::default();
        }
        Ok(Some(_)) => return Outcome::failed("transfer_mismatch"),
        Ok(None) => {}
        Err(_) => return Outcome::failed(MARK_UNAVAILABLE),
    }
    let (root, cap) = match runtime.granted_root(&payload.grant_id) {
        Ok(found) => found,
        Err(reason) => return Outcome::degraded(reason),
    };
    let link = match UploadLink::read(&payload.external_upload) {
        Ok(link) => link,
        Err(code) => return Outcome::failed(code),
    };
    let limit = cap.unwrap_or(u64::MAX).min(payload.max_bytes.get());
    // Off the async threads: a folder on a network share can hang, the heartbeat must not.
    let (listed, size, modified_at) = (name.to_string(), payload.bytes, payload.modified_at);
    let read = move || read_listed(&root, &listed, size, modified_at, limit);
    let bytes = match tokio::task::spawn_blocking(read).await {
        Ok(Ok(bytes)) => bytes,
        Ok(Err(code)) => return Outcome::failed(code),
        Err(_) => return Outcome::failed(FILE_UNREADABLE),
    };
    if marks.assert_writable(transfer_id).is_err() {
        return Outcome::failed(MARK_UNAVAILABLE);
    }
    let mark = SentMark {
        name_sha256: jobs::sha256_hex(name.as_bytes()),
        bytes: payload.bytes,
        modified_at: payload.modified_at,
        sha256: jobs::sha256_hex(&bytes),
    };
    match send(link, bytes).await {
        PutAnswer::Stored => {
            if let Err(err) = marks.write(transfer_id, &mark) {
                // It IS sent. Without the mark it will not be moved, which the
                // report shows; saying "failed" would have it sent again.
                crate::edge::observe("sent_mark_unwritable", err.code());
            }
            Outcome::default()
        }
        PutAnswer::Refused(code) => Outcome::failed(code),
        PutAnswer::Unknown => Outcome::failed(UPLOAD_UNKNOWN),
    }
}

/// The file's bytes, only if it is still exactly the file that was listed.
fn read_listed(
    root: &Path,
    name: &str,
    bytes: u64,
    modified_at: u64,
    limit: u64,
) -> Result<Vec<u8>, &'static str> {
    if bytes > limit {
        return Err(TOO_LARGE);
    }
    let path = folder_scope::file_in(root, name)?;
    let file = open_no_follow(&path).map_err(|err| match err.kind() {
        std::io::ErrorKind::NotFound => FILE_CHANGED,
        _ => FILE_UNREADABLE,
    })?;
    let same = |meta: &std::fs::Metadata| {
        meta.is_file() && meta.len() == bytes && modified_ms(meta) == modified_at
    };
    if !same(&file.metadata().map_err(|_| FILE_UNREADABLE)?) {
        return Err(FILE_CHANGED);
    }
    let content = crate::runtime::read_capped(&file, Some(limit)).map_err(|_| FILE_UNREADABLE)?;
    // Saved over while it was being read: half of each version.
    let after = file.metadata().map_err(|_| FILE_UNREADABLE)?;
    if content.len() as u64 != bytes || !same(&after) {
        return Err(FILE_CHANGED);
    }
    Ok(content)
}

/// Opens `path` itself: a link put there after the check is not followed.
fn open_no_follow(path: &Path) -> std::io::Result<std::fs::File> {
    let mut options = std::fs::OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt as _;
        options.custom_flags(libc::O_NOFOLLOW);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt as _;
        // FILE_FLAG_OPEN_REPARSE_POINT: the link is opened, and is not a regular file.
        options.custom_flags(0x0020_0000);
    }
    options.open(path)
}

// ── move ────────────────────────────────────────────────────────────────────

async fn move_sent(runtime: &DeviceRuntime, job: &EdgeJob) -> Outcome {
    let Ok(payload) = folder_scope::read_payload::<EdgeJobFileMove>(job) else {
        return Outcome::failed(PAYLOAD_INVALID);
    };
    let (name, done_dir) = (payload.name.to_string(), payload.done_dir.to_string());
    let mark = match runtime.sent_marks().read(payload.transfer_id.as_str()) {
        Ok(Some(mark)) => mark,
        // The answer to the sending was lost, so there is no mark; the server asked
        // the destination, which has this file. `move_into` still checks it is this one.
        Ok(None) => match &payload.confirmed {
            Some(file) => SentMark {
                name_sha256: crate::jobs::sha256_hex(name.as_bytes()),
                bytes: file.bytes,
                modified_at: file.modified_at,
                sha256: String::new(),
            },
            None => return Outcome::failed("not_sent_from_here"),
        },
        Err(_) => return Outcome::failed(MARK_UNAVAILABLE),
    };
    let root = match runtime.granted_root(&payload.grant_id) {
        Ok((root, _)) => root,
        Err(reason) => return Outcome::degraded(reason),
    };
    let work = move || move_into(&root, &name, &done_dir, &mark);
    match tokio::task::spawn_blocking(work).await {
        Ok(Ok(())) => Outcome::default(),
        Ok(Err(GRANT_MISS)) => Outcome::degraded(GRANT_MISS),
        Ok(Err(code)) => Outcome::failed(code),
        Err(_) => Outcome::failed("move_failed"),
    }
}

/// Moves `root/name` into `root/done_dir/name` when it is the file `mark` is
/// about. Already moved (a repeated job) is success.
pub fn move_into(
    root: &Path,
    name: &str,
    done_dir: &str,
    mark: &SentMark,
) -> Result<(), &'static str> {
    const DONE_DIR: &str = "done_dir_unusable";
    let is_sent = |path: &Path| {
        std::fs::symlink_metadata(path)
            .is_ok_and(|m| m.is_file() && mark.is_for(name, m.len(), modified_ms(&m)))
    };
    let from = folder_scope::file_in(root, name)?;
    let done = root.join(folder_scope::plain_name(done_dir).map_err(|_| DONE_DIR)?);
    match std::fs::create_dir(&done) {
        Ok(()) => {}
        Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => {}
        Err(_) => return Err(DONE_DIR),
    }
    // A link named like the done folder would carry the file out of the grant.
    if !std::fs::symlink_metadata(&done).is_ok_and(|m| m.is_dir()) {
        return Err(DONE_DIR);
    }
    let to = done.join(name);
    if !from.exists() {
        return if is_sent(&to) {
            Ok(())
        } else {
            Err(FILE_CHANGED)
        };
    }
    if !is_sent(&from) {
        return Err(FILE_CHANGED);
    }
    rename_no_replace(&from, &to).map_err(|err| match err.kind() {
        std::io::ErrorKind::AlreadyExists => "name_taken",
        _ => "move_failed",
    })
}

#[cfg(test)]
#[path = "folder_jobs_tests.rs"]
mod tests;
