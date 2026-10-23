//! Teach commands — the webview's half of "Dạy việc".
//!
//! Kept out of [`crate::ipc`] so that file stays the *surface* definition (the
//! command lists and the window split) rather than growing every handler. The
//! security properties are the same ones the rest of the host holds:
//!
//! * the webview passes **ids and tokens**, never paths or URLs;
//! * the host opens the file dialog, so a file enters the app only from an act
//!   of the user the host witnessed ([`crate::files`]);
//! * the stream is opened by the host because it holds the bearer, and raw text
//!   is relayed to the webview, which owns the one frame parser.

use tauri::Manager as _;
use tauri_plugin_dialog::DialogExt as _;

use crate::chat;
use crate::files::OfferedFile;
use crate::ipc::{IpcError, StreamHandle, new_stream_id, webview_sink};
use crate::teach::{
    self, TeachActivateInput, TeachAttachment, TeachSession, TeachWorker, activate_segments,
    chat_segments, start_segments, undo_segments,
};
use crate::{HostState, MAIN_WINDOW};

/// Event name carrying files the user dropped onto the window.
pub const DROP_EVENT: &str = "cowork://files-dropped";

/// Window events: files dropped onto the window arrive HERE, in the host, so
/// the paths never pass through the webview ([`crate::files`]).
pub fn on_window_event(window: &tauri::Window, event: &tauri::WindowEvent) {
    use tauri::Emitter as _;
    if let tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Drop { paths, .. }) = event {
        let state = window.app_handle().state::<HostState>();
        match state.files().offer(paths) {
            Ok(offered) => {
                let _ = window.emit_to(MAIN_WINDOW, DROP_EVENT, offered);
            }
            Err(err) => {
                let _ = window.emit_to(
                    MAIN_WINDOW,
                    DROP_EVENT,
                    serde_json::json!({ "error": err.code() }),
                );
            }
        }
    }
}

/// `teach_pick_files` — open the native picker and return tokens.
///
/// The dialog is opened by the **host**; the webview holds no `dialog:` plugin
/// permission, so it cannot open one of its own choosing or learn a path.
#[tauri::command]
pub async fn teach_pick_files(app: tauri::AppHandle) -> Result<Vec<OfferedFile>, IpcError> {
    let (tx, rx) = tokio::sync::oneshot::channel();
    app.dialog()
        .file()
        .set_title("Chọn tệp mẫu để dạy việc")
        .add_filter(
            "Bảng tính & tài liệu",
            &["xlsx", "xls", "csv", "pdf", "docx", "txt", "md", "zip"],
        )
        .pick_files(move |picked| {
            let _ = tx.send(picked);
        });
    let picked = rx
        .await
        .map_err(|_| IpcError::Host("file_dialog_cancelled".into()))?;
    let paths: Vec<std::path::PathBuf> = picked
        .unwrap_or_default()
        .into_iter()
        .filter_map(|p| p.into_path().ok())
        .collect();
    Ok(app.state::<HostState>().files().offer(&paths)?)
}

/// `teach_start` — create a teaching session, optionally seeded with files.
///
/// `POST /{teach}/from-requirement` as multipart, because that route takes the
/// requirement document in the same request as the name and description.
#[tauri::command]
pub async fn teach_start(
    state: tauri::State<'_, HostState>,
    name: String,
    description: String,
    file_tokens: Vec<String>,
) -> Result<TeachSession, IpcError> {
    let start = teach::validate_start(&name, &description, &file_tokens)?;
    let mut form = reqwest::multipart::Form::new()
        .text("name", start.name)
        .text("description", start.description);
    // The route accepts ONE document; the rest are attached to the session
    // afterwards with `teach_attach`.
    if let Some(token) = start.file_tokens.first() {
        let (filename, bytes) = state.files().take(token)?;
        form = form.part(
            "file",
            reqwest::multipart::Part::bytes(bytes).file_name(filename),
        );
    }

    let bearer = state.bearer().await?;
    let segments = start_segments();
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .multipart(form);
    let body = state.core().json("teach.start", request).await?;
    Ok(TeachSession::from_response(&body)?)
}

/// `teach_attach` — upload more sample files into an existing session.
#[tauri::command]
pub async fn teach_attach(
    state: tauri::State<'_, HostState>,
    session_id: String,
    file_tokens: Vec<String>,
    content_kind: Option<String>,
) -> Result<Vec<TeachAttachment>, IpcError> {
    let session_id = crate::http::safe_id("session_id", &session_id)?;
    let content_kind = teach::validate_content_kind(content_kind.as_deref())?;
    if file_tokens.is_empty() {
        return Err(IpcError::InvalidRequest("file_tokens_empty".into()));
    }
    let bearer = state.bearer().await?;
    let mut attached = Vec::new();
    for token in &file_tokens {
        let (filename, bytes) = state.files().take(token)?;
        let size = bytes.len() as u64;
        let form = reqwest::multipart::Form::new()
            .text("session_id", session_id.clone())
            .text("content_kind", content_kind.clone())
            .text("input_name", filename.clone())
            .part(
                "file",
                reqwest::multipart::Part::bytes(bytes).file_name(filename.clone()),
            );
        let request = state
            .core()
            .request(
                reqwest::Method::POST,
                &["uploads"],
                &bearer,
                &teach::with_door(&[]),
            )?
            .multipart(form);
        let body = state.core().json("teach.upload", request).await?;
        attached.push(TeachAttachment::from_response(&filename, size, &body));
    }
    Ok(attached)
}

/// `teach_send` — one teaching turn, relayed as a stream.
///
/// Returns as soon as the stream is open; the named SSE events arrive as
/// `cowork://stream-chunk` text carrying the handle's `stream_id`, exactly like
/// `chat_send`.
#[tauri::command]
pub async fn teach_send(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    session_id: String,
    message: String,
) -> Result<StreamHandle, IpcError> {
    let turn = teach::validate_turn(&session_id, &message)?;
    let bearer = state.bearer().await?;
    let segments = chat_segments(&turn.session_id);
    let request = state
        .core()
        .stream_request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .json(&serde_json::json!({ "message": turn.message }));
    let response = state.core().send("teach.chat", request).await?;

    let stream_id = new_stream_id();
    let handle = StreamHandle {
        stream_id: stream_id.clone(),
    };
    let sink = webview_sink(app, MAIN_WINDOW);
    tauri::async_runtime::spawn(async move {
        // `relay` always emits an end frame, so a failure is already reported.
        let _ = chat::relay(&stream_id, response, &sink).await;
    });
    Ok(handle)
}

/// `teach_workers` — the digital workers this person may hand a workflow to.
///
/// Needed because activation **requires** an owner (ADR-0058): without a list
/// the user has nothing to choose, and the route would answer 422.
#[tauri::command]
pub async fn teach_workers(
    state: tauri::State<'_, HostState>,
) -> Result<Vec<TeachWorker>, IpcError> {
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(reqwest::Method::GET, &["workers"], &bearer, &[])?
        // Only an active worker can own a running workflow, and the picker is a
        // short list rather than a paged table.
        .query(&[("status", "active"), ("limit", "200")]);
    let body = state.core().json("teach.workers", request).await?;
    Ok(TeachWorker::list_from_response(&body))
}

/// `teach_activate` — publish what was taught, with its owning worker.
///
/// `POST /teach/{session_id}/activate` — the ONE activation door since TB O-7
/// retired `POST /teams/{id}/activate`: it makes `worker_id` mandatory and binds
/// `workflows.worker_id`, which is what later decides who may run and approve it.
#[tauri::command]
pub async fn teach_activate(
    state: tauri::State<'_, HostState>,
    input: TeachActivateInput,
) -> Result<serde_json::Value, IpcError> {
    let activation = teach::validate_activation(
        &input.session_id,
        &input.worker_id,
        &input.workflow_name,
        &input.schedule,
        input.schedule_mode.as_deref(),
    )?;
    let bearer = state.bearer().await?;
    let segments = activate_segments(&activation.session_id);
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .json(&serde_json::json!({
            "worker_id": activation.worker_id,
            "workflow_name": activation.workflow_name,
            "schedule": activation.schedule,
            "schedule_mode": activation.schedule_mode,
            "department_scope": input.department_scope.unwrap_or_default(),
            "notify_on": input.notify_on.unwrap_or_default(),
            "supervisor": input.supervisor.unwrap_or_default(),
        }));
    Ok(state.core().json("teach.activate", request).await?)
}

/// `teach_undo` — take back one turn, restoring the draft before it.
#[tauri::command]
pub async fn teach_undo(
    state: tauri::State<'_, HostState>,
    session_id: String,
    turn_id: String,
) -> Result<serde_json::Value, IpcError> {
    let session_id = crate::http::safe_id("session_id", &session_id)?;
    let turn_id = crate::http::safe_id("turn_id", &turn_id)?;
    let bearer = state.bearer().await?;
    let segments = undo_segments(&session_id);
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .json(&serde_json::json!({ "turn_id": turn_id }));
    Ok(state.core().json("teach.undo", request).await?)
}
