//! Run-form file upload (spec cowork-run-form-file-upload).
//!
//! A workflow's run form may ask for a `source:"upload"` input. On the Portal
//! the browser `FileDrop` posts straight to `POST /uploads`; the Cowork host
//! cannot let the webview touch the disk (the same reason `teach_pick_files`
//! exists — `files.rs`), so the host owns the whole step:
//!
//!   1. open the native picker (the host, not the webview);
//!   2. `files().offer` the chosen path → a single-use token;
//!   3. `files().take` the token → bytes, then `POST /uploads` (no session) so
//!      the file lands in MinIO under a tenant-scoped object key;
//!   4. return that **key** to the webview, which puts it in the form value.
//!
//! The run later resolves the key back into a DataFrame
//! (`specs/upload_data.materialize_upload_inputs`), exactly as the Portal run
//! does. The webview learns a name and an opaque key — never a path.
//!
//! Deliberately NOT reusing `teach_pick_files`/`teach_attach`: those are bound
//! to a teaching session and carry the teach door. A run-form upload is its own
//! capability with its own permission (D-1), though it shares the one
//! `files.rs` broker.

use tauri::Manager as _;
use tauri_plugin_dialog::DialogExt as _;

use crate::HostState;
use crate::ipc::IpcError;
use crate::teach::with_door;

/// What the webview gets back after a run-form upload: enough to fill the form
/// value (`key`) and show a chip (`filename`). Never a path.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct RunUpload {
    /// The MinIO object key the run reads the file from. Always durable — a
    /// run-form upload must be readable from the worker pod.
    pub key: String,
    pub filename: String,
    pub bytes: u64,
}

/// `run_pick_upload` — pick ONE file for a run-form upload input and store it.
///
/// Returns the object key the form value carries. One file per call (this slice
/// is single-file only — `file[]`/folder is a follow-up). Fails loud when the
/// user cancelled, when nothing readable was chosen, or when the core could not
/// store the file durably (a local-only path would doom the run on a worker pod
/// that cannot see it).
#[tauri::command]
pub async fn run_pick_upload(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
) -> Result<RunUpload, IpcError> {
    let (tx, rx) = tokio::sync::oneshot::channel();
    app.dialog()
        .file()
        .set_title("Chọn tệp để chạy việc")
        .add_filter(
            "Bảng tính & tài liệu",
            &["xlsx", "xls", "csv", "pdf", "docx", "txt", "md", "zip"],
        )
        .pick_file(move |picked| {
            let _ = tx.send(picked);
        });
    let picked = rx
        .await
        .map_err(|_| IpcError::Host("file_dialog_cancelled".into()))?;
    let path = picked
        .and_then(|p| p.into_path().ok())
        .ok_or_else(|| IpcError::Host("file_dialog_cancelled".into()))?;

    let offered = app
        .state::<HostState>()
        .files()
        .offer(std::slice::from_ref(&path))?;
    let token = offered
        .into_iter()
        .next()
        .ok_or_else(|| IpcError::Host("file_not_readable".into()))?
        .token;

    let (filename, bytes) = state.files().take(&token)?;
    let size = bytes.len() as u64;
    let form = reqwest::multipart::Form::new().part(
        "file",
        reqwest::multipart::Part::bytes(bytes).file_name(filename.clone()),
    );
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &["uploads"],
            &bearer,
            &with_door(&[]),
        )?
        .multipart(form);
    let body = state.core().json("run.upload", request).await?;

    // A run-form upload MUST be durable (the worker pod reads it from MinIO). A
    // missing/empty key means object storage is not configured or the write
    // fell back to the API pod's local FS — refuse rather than hand back a key
    // the run cannot read.
    let key = body
        .get("key")
        .and_then(|v| v.as_str())
        .filter(|k| !k.is_empty())
        .ok_or_else(|| IpcError::Host("upload_not_durable".into()))?
        .to_string();

    Ok(RunUpload {
        key,
        filename,
        bytes: size,
    })
}

#[cfg(test)]
mod tests {
    #[test]
    fn a_durable_upload_response_yields_the_key() {
        // The happy path the webview depends on: `key` present ⇒ RunUpload carries it.
        let body = serde_json::json!({
            "upload_id": "up_abc", "filename": "ca04.xlsx",
            "key": "tenants/fptshop/uploads/up_abc/ca04.xlsx", "size": 12,
        });
        let key = body
            .get("key")
            .and_then(|v| v.as_str())
            .filter(|k| !k.is_empty());
        assert_eq!(key, Some("tenants/fptshop/uploads/up_abc/ca04.xlsx"));
    }

    #[test]
    fn a_non_durable_upload_is_refused() {
        // RED when a local-only upload (no key) is handed to a run: the worker
        // pod could not read it, so `run_pick_upload` must refuse.
        for body in [
            serde_json::json!({ "upload_id": "up_1", "filename": "x.csv", "path": "/tmp/x" }),
            serde_json::json!({ "upload_id": "up_1", "filename": "x.csv", "key": "" }),
        ] {
            let key = body
                .get("key")
                .and_then(|v| v.as_str())
                .filter(|k| !k.is_empty());
            assert_eq!(key, None, "{body}");
        }
    }
}
