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
use tauri_plugin_opener::OpenerExt as _;

use crate::chat;
use crate::files::OfferedFile;
use crate::ipc::{IpcError, StreamHandle, new_stream_id, webview_sink};
use crate::ipc_chat_attach;
use crate::teach::{
    self, TeachActivateInput, TeachAttachment, TeachSession, TeachWorker, activate_segments,
    chat_segments, propose_segments, start_segments, trial_segments, undo_segments,
};
use crate::{HostState, MAIN_WINDOW};

/// Event name carrying files the user dropped onto the window:
/// `{files, x, y}` (or `{error, x, y}`), the point in CSS px so the webview
/// routes the drop to ONE consumer — the chat column or "Dạy việc" (a token
/// works once, so two listeners taking the same drop would be a race).
pub const DROP_EVENT: &str = "cowork://files-dropped";

/// Window events: files dropped onto the window arrive HERE, in the host, so
/// the paths never pass through the webview ([`crate::files`]). Drag movement
/// is relayed as a bare point ([`ipc_chat_attach::DRAG_EVENT`]) so the chat
/// column can light up as a drop target.
pub fn on_window_event(window: &tauri::Window, event: &tauri::WindowEvent) {
    use tauri::Emitter as _;
    let tauri::WindowEvent::DragDrop(drag) = event else {
        return;
    };
    let scale = window.scale_factor().unwrap_or(1.0);
    match drag {
        tauri::DragDropEvent::Drop { paths, position } => {
            let state = window.app_handle().state::<HostState>();
            let payload = ipc_chat_attach::drop_payload(
                state.files().offer(paths),
                ipc_chat_attach::css_point(*position, scale),
            );
            let _ = window.emit_to(MAIN_WINDOW, DROP_EVENT, payload);
            let _ = window.emit_to(
                MAIN_WINDOW,
                ipc_chat_attach::DRAG_EVENT,
                serde_json::Value::Null,
            );
        }
        tauri::DragDropEvent::Enter { position, .. } | tauri::DragDropEvent::Over { position } => {
            let point = ipc_chat_attach::css_point(*position, scale);
            let _ = window.emit_to(MAIN_WINDOW, ipc_chat_attach::DRAG_EVENT, point);
        }
        _ => {
            let _ = window.emit_to(
                MAIN_WINDOW,
                ipc_chat_attach::DRAG_EVENT,
                serde_json::Value::Null,
            );
        }
    }
}

/// `teach_pick_files` — open the native picker and return tokens.
///
/// The dialog is opened by the **host**; the webview holds no `dialog:` plugin
/// permission, so it cannot open one of its own choosing or learn a path.
///
/// `kind` picks the filter the dialog shows so the person cannot pick a file the
/// route will reject later: `document` = the requirement document the analyze
/// route accepts; `table` = a sample spreadsheet. An unknown/absent kind falls
/// back to the broad filter (back-compat for the single-picker call site).
#[tauri::command]
pub async fn teach_pick_files(
    app: tauri::AppHandle,
    kind: Option<String>,
) -> Result<Vec<OfferedFile>, IpcError> {
    let (title, filter_name, extensions): (&str, &str, &[&str]) = match kind.as_deref() {
        Some("document") => (
            "Chọn tài liệu mô tả công việc",
            "Tài liệu",
            &["pdf", "docx", "txt", "md"],
        ),
        Some("table") => (
            "Chọn dữ liệu mẫu (bảng tính)",
            "Bảng tính",
            &["xlsx", "xls", "csv"],
        ),
        _ => (
            "Chọn tệp mẫu để dạy việc",
            "Bảng tính & tài liệu",
            &["xlsx", "xls", "csv", "pdf", "docx", "txt", "md", "zip"],
        ),
    };
    let (tx, rx) = tokio::sync::oneshot::channel();
    app.dialog()
        .file()
        .set_title(title)
        .add_filter(filter_name, extensions)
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

/// `teach_attach_sample` — upload ONE sample file into a fixed slot (`input` or
/// `output`) via `POST /teach/{id}/intake/sample-columns`.
///
/// This is the path that persists `sample_columns` (so the file shows in the
/// draft's `uploaded_samples` AND can later be removed with `teach_delete_sample`) —
/// the Portal uses the same route. One file per call, because the route detects
/// columns per upload.
#[tauri::command]
pub async fn teach_attach_sample(
    state: tauri::State<'_, HostState>,
    session_id: String,
    slot: String,
    file_token: String,
) -> Result<serde_json::Value, IpcError> {
    let slot = teach::validate_sample_slot(&session_id, &slot)?;
    let (filename, bytes) = state.files().take(&file_token)?;
    let form = reqwest::multipart::Form::new()
        .text("slot_id", slot.slot_id.clone())
        .text("input_name", slot.input_name.clone())
        .part(
            "file",
            reqwest::multipart::Part::bytes(bytes).file_name(filename),
        );
    let bearer = state.bearer().await?;
    let segments = teach::sample_columns_segments(&slot.session_id);
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .multipart(form);
    Ok(state.core().json("teach.attach_sample", request).await?)
}

/// `teach_delete_sample` — remove one sample file (or a whole slot) from a session.
///
/// Mirrors the Portal's "gỡ file mẫu": `DELETE /teach/{session_id}/intake/sample-columns`
/// with `slot_id` (+ optional `filename`) as QUERY params. The route is idempotent, so a
/// stale click (the file already gone) still succeeds — the webview never has to guess.
#[tauri::command]
pub async fn teach_delete_sample(
    state: tauri::State<'_, HostState>,
    session_id: String,
    slot_id: String,
    filename: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let del = teach::validate_delete_sample(&session_id, &slot_id, filename.as_deref())?;
    let bearer = state.bearer().await?;
    let segments = teach::delete_sample_segments(&del.session_id);
    // slot_id/filename ride as QUERY (the route reads them there — a slot_id with
    // a `/` would break a path match even percent-encoded, BE TD-0003). An empty
    // filename clears the whole slot, exactly as the route has it.
    let query: Vec<(&str, String)> = vec![("slot_id", del.slot_id), ("filename", del.filename)];
    let request = state
        .core()
        .request(
            reqwest::Method::DELETE,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .query(&query);
    Ok(state.core().json("teach.delete_sample", request).await?)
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
    // Structured schedule (R-5): validated field-by-field here, then forwarded to the
    // route's `schedule_spec` in snake_case (BE field names), beside the NL `schedule`.
    let schedule_spec = match input.schedule_spec {
        Some(spec) => {
            let spec = spec.validated()?;
            Some(serde_json::json!({
                "freq": spec.freq,
                "time": spec.time,
                "day_of_week": spec.day_of_week,
                "day_of_month": spec.day_of_month,
            }))
        }
        None => None,
    };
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
            "schedule_spec": schedule_spec,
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

/// `teach_propose` — build the team for an analyzed session.
///
/// `POST /teach/{session_id}/propose` — the ONE route that writes the team
/// proposal / skill specs / graph an `activate` then requires. The body is an
/// empty object: the route reads an optional `accept_map_folds` directive and
/// treats its absence as "just compose" (`routes_teams_propose.requested_folds`),
/// so Cowork's propose carries no directive. Idempotent — a re-propose on an
/// unchanged analysis returns the cached team. The webview reloads the draft
/// afterwards; this returns the raw envelope it does not read.
#[tauri::command]
pub async fn teach_propose(
    state: tauri::State<'_, HostState>,
    session_id: String,
) -> Result<serde_json::Value, IpcError> {
    let session_id = crate::http::safe_id("session_id", &session_id)?;
    let bearer = state.bearer().await?;
    let segments = propose_segments(&session_id);
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .json(&serde_json::json!({}));
    Ok(state.core().json("teach.propose", request).await?)
}

/// `teach_trial` — chạy thử (tùy chọn) trên dữ liệu mẫu, Mode A.
///
/// `POST /teach/{session_id}/trial` body `{"mode":"sample"}`. Mode A kiểm nhanh
/// op-chain trên mẫu, KHÔNG bị publish-gate (spec cowork-teach-trial-preview R-F1):
/// người dùng xem trước kết quả trước khi kích hoạt, không chạy cũng không sao.
/// Trả nguyên envelope `{ok,data}` — webview chiếu qua `teachTrialModel`.
#[tauri::command]
pub async fn teach_trial(
    state: tauri::State<'_, HostState>,
    session_id: String,
) -> Result<serde_json::Value, IpcError> {
    let session_id = crate::http::safe_id("session_id", &session_id)?;
    let bearer = state.bearer().await?;
    let segments = trial_segments(&session_id);
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &segments.iter().map(String::as_str).collect::<Vec<_>>(),
            &bearer,
            &teach::with_door(&[]),
        )?
        .json(&serde_json::json!({ "mode": "sample" }));
    Ok(state.core().json("teach.trial", request).await?)
}

/// `artifact_download_url` — tải một file kết quả (spec cowork-teach-trial-preview R-E1).
///
/// `GET /artifacts/{artifact_id}/download-url` trả JSON `{url, filename}` presigned
/// (bearer LIVE — tránh token stale, bài học `download-error-ux`). Host MỞ URL đó
/// bằng system opener, nên URL presigned KHÔNG lọt vào page script (giảm bề mặt
/// tấn công). `artifact_id` là số nguyên dương — chặn giá trị lạ trước khi gọi.
#[tauri::command]
pub async fn artifact_download_url(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    artifact_id: i64,
) -> Result<(), IpcError> {
    if artifact_id <= 0 {
        return Err(IpcError::Host("invalid_request:artifact_id".into()));
    }
    let bearer = state.bearer().await?;
    let aid = artifact_id.to_string();
    let request = state.core().request(
        reqwest::Method::GET,
        &["artifacts", &aid, "download-url"],
        &bearer,
        &[],
    )?;
    let body = state.core().json("artifact.download_url", request).await?;
    let url = body
        .get("url")
        .and_then(serde_json::Value::as_str)
        .filter(|u| u.starts_with("http://") || u.starts_with("https://"))
        .ok_or_else(|| IpcError::Host("artifact_download_url:no_url".into()))?;
    app.opener()
        .open_url(url, None::<&str>)
        .map_err(|e| IpcError::Host(format!("artifact_download_url:open:{e}")))
}
