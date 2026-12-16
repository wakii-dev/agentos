//! "Chọn thư mục" for a shift that waits for one, and telling the server what
//! this build understands (spec cowork-folder-transfer R-1, D-2, D-3).
//!
//! The webview names a JOB, never a path: the folder comes out of the operating
//! system's own dialog, which the host opens, and choosing it there is the
//! person's consent for that folder. The host then calls
//! `POST /devices/jobs/{job_id}/folder {device_id, root}` with its own bearer;
//! the server turns it into a signed grant and starts the job on this machine.
//! The webview is told only whether a folder was chosen.
//!
//! [`announce`] (`POST /devices/{device_id}/client`) is what lets the server send
//! this machine the new kinds and the new pack member: a build that never says
//! so keeps receiving exactly what it received before.

use std::time::Duration;

use tauri::Manager as _;

use crate::http::{CoreClient, safe_id};
use crate::ipc::IpcError;
use crate::{HostState, folder_jobs};

/// Tries to announce before giving up until the next attach: right after a
/// start the channel can be up before the session is restored.
const ANNOUNCE_TRIES: u32 = 8;
const ANNOUNCE_EVERY: Duration = Duration::from_secs(5);

/// `POST /devices/{device_id}/client`; the answer must name the feature, or the
/// server will not send this machine a folder job.
pub async fn announce(core: &CoreClient, bearer: &str, device_id: &str) -> Result<(), IpcError> {
    let device_id = safe_id("device_id", device_id)?;
    let request = core
        .request(
            reqwest::Method::POST,
            &["devices", &device_id, "client"],
            bearer,
            &[],
        )?
        .json(&serde_json::json!({ "features": [folder_jobs::FEATURE] }));
    let body = core.json("devices.client", request).await?;
    let known = body
        .get("features")
        .and_then(|v| v.as_array())
        .is_some_and(|names| names.iter().any(|n| n == folder_jobs::FEATURE));
    if known {
        Ok(())
    } else {
        Err(IpcError::Host("folder_transfer_not_supported".into()))
    }
}

/// Announces in the background after an attach. A refusal is logged and left:
/// [`device_job_pick_folder`] announces again before it needs the answer.
pub fn announce_after_attach(app: tauri::AppHandle, device_id: String) {
    tauri::async_runtime::spawn(async move {
        let mut last = String::new();
        for _ in 0..ANNOUNCE_TRIES {
            let state = app.state::<HostState>();
            let outcome = match state.bearer().await {
                Ok(bearer) => announce(state.core(), &bearer, &device_id).await,
                Err(err) => Err(err),
            };
            match outcome {
                Ok(()) => return,
                Err(err) => last = err.to_string(),
            }
            tokio::time::sleep(ANNOUNCE_EVERY).await;
        }
        crate::edge::observe("announce_failed", &last);
    });
}

/// `POST /devices/jobs/{job_id}/folder`; the answer must be the same job.
pub async fn attach(
    core: &CoreClient,
    bearer: &str,
    job_id: &str,
    device_id: &str,
    root: &str,
) -> Result<(), IpcError> {
    let request = core
        .request(
            reqwest::Method::POST,
            &["devices", "jobs", job_id, "folder"],
            bearer,
            &[],
        )?
        .json(&serde_json::json!({ "device_id": device_id, "root": root }));
    let body = core.json("devices.jobs.folder", request).await?;
    if body.get("job_id").and_then(|v| v.as_str()) == Some(job_id) {
        Ok(())
    } else {
        Err(IpcError::Host("folder_answer_mismatch".into()))
    }
}

/// `device_job_pick_folder` — opens the folder dialog and starts the job with
/// what was chosen. `false` = the person closed the dialog; the shift waits on.
#[tauri::command]
pub async fn device_job_pick_folder(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    job_id: String,
) -> Result<bool, IpcError> {
    let job_id = safe_id("job_id", &job_id)?;
    let device_id = state
        .device()
        .status()
        .device_id
        .ok_or_else(|| IpcError::InvalidRequest("device_not_linked".into()))?;
    // Before the dialog: a choice that could not be used is not asked for.
    announce(state.core(), &state.bearer().await?, &device_id).await?;
    let Some(root) = pick(&app).await? else {
        return Ok(false);
    };
    // The dialog can stay open for a long time; take the bearer again.
    let bearer = state.bearer().await?;
    attach(state.core(), &bearer, &job_id, &device_id, &root).await?;
    Ok(true)
}

#[cfg(desktop)]
async fn pick(app: &tauri::AppHandle) -> Result<Option<String>, IpcError> {
    use tauri_plugin_dialog::DialogExt as _;
    let (tx, rx) = tokio::sync::oneshot::channel();
    app.dialog()
        .file()
        .set_title("Chọn thư mục để Cowork đọc, gửi và chuyển tệp trong đó")
        .pick_folder(move |picked| {
            let _ = tx.send(picked);
        });
    let picked = rx
        .await
        .map_err(|_| IpcError::Host("folder_dialog_cancelled".into()))?;
    let Some(folder) = picked else {
        return Ok(None);
    };
    let path = folder
        .into_path()
        .map_err(|_| IpcError::InvalidRequest("folder_not_local".into()))?;
    // A name this host cannot spell exactly would be granted as another folder.
    path.to_str()
        .map(|root| Some(root.to_string()))
        .ok_or_else(|| IpcError::InvalidRequest("folder_name_unreadable".into()))
}

/// Mobile is a UI-only mode (ADR-0059 §1): it has no folder to give.
#[cfg(not(desktop))]
async fn pick(_app: &tauri::AppHandle) -> Result<Option<String>, IpcError> {
    Err(IpcError::InvalidRequest("desktop_only".into()))
}
