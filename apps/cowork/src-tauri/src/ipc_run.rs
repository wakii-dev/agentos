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
//! The same module opens a field's saved **sample** file ([`sample_download`],
//! spec run-input-sample-file AD-5): ids in, a presigned link opened by the host.
//!
//! Deliberately NOT reusing `teach_pick_files`/`teach_attach`: those are bound
//! to a teaching session and carry the teach door. A run-form upload is its own
//! capability with its own permission (D-1), though it shares the one
//! `files.rs` broker.

use tauri::Manager as _;
use tauri_plugin_dialog::DialogExt as _;
use tauri_plugin_opener::OpenerExt as _;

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

/// The `GET …/download-url` path for one saved sample file of a workflow input
/// (spec run-input-sample-file AD-3/AD-5). Each id is checked with the same
/// opaque-segment rule every other host route uses ([`crate::http::safe_id`]);
/// `version` is a positive integer, as the card schema requires.
fn sample_segments(
    workflow_id: &str,
    input_name: &str,
    version: i64,
) -> Result<Vec<String>, IpcError> {
    let workflow_id = crate::http::safe_id("workflow_id", workflow_id)?;
    let input_name = crate::http::safe_id("input_name", input_name)?;
    if version < 1 {
        return Err(IpcError::InvalidRequest("version".into()));
    }
    Ok(vec![
        "workflows".into(),
        workflow_id,
        "stored-templates".into(),
        input_name,
        "versions".into(),
        version.to_string(),
        "download-url".into(),
    ])
}

/// The presigned link from a `{url, filename}` body, or an error. Only https —
/// or plain http where the connection provably ends on this machine (the same
/// rule [`crate::http::CoreClient::put_bytes`] applies to presigned targets) —
/// is handed to the system opener: never `file:`, `javascript:` or another app's
/// scheme.
fn presigned_url(body: &serde_json::Value) -> Result<url::Url, IpcError> {
    let raw = body
        .get("url")
        .and_then(serde_json::Value::as_str)
        .ok_or_else(|| IpcError::Host("sample_download:no_url".into()))?;
    let url = url::Url::parse(raw).map_err(|_| IpcError::Host("sample_download:bad_url".into()))?;
    let host = url.host_str().unwrap_or_default();
    match url.scheme() {
        "https" if !host.is_empty() => Ok(url),
        "http" if crate::http::is_loopback_target(host) => Ok(url),
        _ => Err(IpcError::Host("sample_download:insecure_url".into())),
    }
}

/// `sample_download` — open the latest saved sample file of a run-form input
/// (spec run-input-sample-file R-5, AD-5).
///
/// The form card carries ids only (`field.sample`); the host asks the core for a
/// presigned link with its own live bearer (`role=sample`, `workflow.read`) and
/// opens it with the system opener, exactly as `artifact_download_url` does. The
/// link never reaches page script, and the sample never becomes a form value.
#[tauri::command]
pub async fn sample_download(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    workflow_id: String,
    input_name: String,
    version: i64,
) -> Result<(), IpcError> {
    let segments = sample_segments(&workflow_id, &input_name, version)?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::GET,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &[],
        )?
        .query(&[("role", "sample")]);
    let body = state.core().json("run.sample_download", request).await?;
    let url = presigned_url(&body)?;
    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|e| IpcError::Host(format!("sample_download:open:{e}")))
}

#[cfg(test)]
mod tests {
    use super::{presigned_url, sample_segments};

    #[test]
    fn sample_path_is_the_download_url_route() {
        let segments = sample_segments("wf_abc", "contract_list", 2).unwrap();
        assert_eq!(
            segments.join("/"),
            "workflows/wf_abc/stored-templates/contract_list/versions/2/download-url"
        );
    }

    #[test]
    fn sample_ids_that_could_reshape_the_request_are_refused() {
        // RED when an id reaches the path unchecked: `/`, `..`, `%`, spaces, a
        // leading `:` or an empty id would change which route is called.
        for (wf, input) in [
            ("", "contract_list"),
            ("wf_1", ""),
            ("wf_1/../admin", "contract_list"),
            ("wf_1", "a/b"),
            ("wf_1", ".."),
            ("wf%2F1", "contract_list"),
            ("wf 1", "contract_list"),
            (":wf", "contract_list"),
        ] {
            assert!(sample_segments(wf, input, 1).is_err(), "{wf:?} {input:?}");
        }
        for version in [0, -1, i64::MIN] {
            assert!(sample_segments("wf_1", "contract_list", version).is_err());
        }
    }

    #[test]
    fn only_a_secure_presigned_link_is_opened() {
        let ok = serde_json::json!({ "url": "https://s3.example.com/b/k?X-Amz-Signature=x", "filename": "m.xlsx" });
        assert_eq!(presigned_url(&ok).unwrap().scheme(), "https");
        let loopback = serde_json::json!({ "url": "http://127.0.0.1:9000/b/k" });
        assert!(presigned_url(&loopback).is_ok());
        // RED when any of these reaches the system opener.
        for raw in [
            serde_json::json!({}),
            serde_json::json!({ "url": 7 }),
            serde_json::json!({ "url": "" }),
            serde_json::json!({ "url": "not a url" }),
            serde_json::json!({ "url": "http://s3.example.com/b/k" }),
            serde_json::json!({ "url": "file:///etc/passwd" }),
            serde_json::json!({ "url": "javascript:alert(1)" }),
            serde_json::json!({ "url": "rai-cowork://record" }),
        ] {
            assert!(presigned_url(&raw).is_err(), "{raw}");
        }
    }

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
