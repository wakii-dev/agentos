//! Where a machine's journal lives, and its end. Split from `supervisor.rs` to keep it
//! under the size budget.

use std::path::Path;

use tauri::Manager as _;

use crate::HostState;
use crate::edge;
use crate::journal::{Journal, JournalError};

/// Deletes the journal of a link that ended while no channel task ran to do it.
pub fn wipe_journal(app: &tauri::AppHandle, device_id: &str) {
    let wiped = app
        .path()
        .app_local_data_dir()
        .map_err(|err| JournalError::Path(err.to_string()))
        .and_then(|root| Journal::for_device(&root, device_id)?.forget());
    if let Err(err) = wiped {
        edge::observe("journal_wipe_failed", err.code());
    }
}

/// This machine's journal, under the app's own LOCAL data directory.
///
/// Local, not roaming (R-6): on Windows `app_data_dir()` is `%APPDATA%`
/// (Roaming), which a domain profile copies to other machines at logon — and
/// the journal is this machine's record, meaningless (and misleading) anywhere
/// else. On macOS and Linux both directories are the same path.
///
/// One directory per `device_id` ([`Journal::for_device`]), so a machine that is
/// unlinked and enrolled again starts with an empty journal instead of
/// inheriting the previous registration's sequence mark.
pub(super) fn open_journal(app: &tauri::AppHandle) -> Result<Journal, JournalError> {
    let device_id = app
        .state::<HostState>()
        .device()
        .status()
        .device_id
        .ok_or_else(|| JournalError::Path("unlinked".into()))?;
    let path_err = |err: tauri::Error| JournalError::Path(err.to_string());
    let root = app.path().app_local_data_dir().map_err(path_err)?;
    let previous = app.path().app_data_dir().map_err(path_err)?;
    move_journal_once(&previous, &root)?;
    Journal::for_device(&root, &device_id)
}

/// Moves a journal written by an earlier build (under `previous`) to `root`.
///
/// One `rename` of the whole `edge-journal` directory, so either everything
/// moved or nothing did. Fail-loud: a journal that cannot be moved, or one that
/// exists in both places, is an error — the channel then does not start
/// (`journal_unavailable`), because opening an empty journal next to the real
/// one would replay or drop the jobs it records.
pub(super) fn move_journal_once(previous: &Path, root: &Path) -> Result<(), JournalError> {
    if previous == root {
        return Ok(());
    }
    let old = previous.join(crate::journal::JOURNAL_DIR);
    if !old.exists() {
        return Ok(());
    }
    let new = root.join(crate::journal::JOURNAL_DIR);
    if new.exists() {
        return Err(JournalError::Path("journal_in_two_places".into()));
    }
    let moved = std::fs::create_dir_all(root).and_then(|()| std::fs::rename(&old, &new));
    moved.map_err(|err| JournalError::Unwritable(format!("journal_move:{}", err.kind())))?;
    edge::observe("journal_moved", "app_local_data_dir");
    Ok(())
}
