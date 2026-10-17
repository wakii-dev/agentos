//! The IPC surface the webview may reach — and the one it may never reach.
//!
//! B-P0-5 (ADR-0059 §5, plan §2.9): the main window renders text that comes from
//! the knowledge base, the notebook, A2A and MCP. One `<img onerror=…>` in that
//! text must not be able to approve a write effect. So the decision command is
//! **not reachable from the main window at all**:
//!
//! * `capabilities/main.json` grants [`MAIN_WINDOW_COMMANDS`] — the read/send set.
//! * `capabilities/approval.json` grants [`APPROVAL_WINDOW_COMMANDS`] — only the
//!   decision, and only to the host-owned `approval` window, which never loads
//!   remote content.
//! * [`assert_decision_window`] re-checks the calling window's label at runtime.
//!   The capability is the gate; this is the second lock, because a capability
//!   file is one careless edit away from a wider grant.
//! * The content shown in that window is **fetched by the host** from
//!   `GET /approvals` ([`approvals_review`]), never passed in by the webview — so
//!   a compromised webview cannot show a benign row while deciding another one.
//! * `approve_task` / `run_taught_action` are listed in [`FORBIDDEN_IPC_COMMANDS`]
//!   so their absence is asserted by a test instead of relying on memory.
//!
//! The other half of this module is deterministic input validation: ids become
//! URL path segments and `Idempotency-Key` becomes a header, so both are checked
//! here rather than trusted (see `http::safe_id` / `http::safe_header_value`).

use std::fmt;

use serde::{Deserialize, Serialize, Serializer};
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_opener::OpenerExt as _;

use crate::auth::{self, AuthError, LoopbackRedirect, PkcePair};
use crate::chat::{self, ChunkSink, StreamChunk, StreamEnd};
use crate::http::{HttpError, safe_header_value, safe_id};
use crate::keychain::{AuthStatus, KeychainError};
use crate::updater::{self, UpdateError, UpdateStatus};
use crate::{APPROVAL_WINDOW, HostState, MAIN_WINDOW};

/// Commands registered with `tauri::generate_handler!`, in the same order.
///
/// Mirrors the build-time allowlist in `build.rs` (`AppManifest::commands`),
/// which is what generates the `allow-…` permission each capability names.
/// `tests/ipc_surface.rs` fails when the two drift.
pub const IPC_COMMANDS: &[&str] = &[
    "device_status",
    "auth_login",
    "auth_status",
    "auth_sign_out",
    "chat_send",
    "runs_subscribe",
    "approvals_list",
    "approvals_review",
    "approvals_decide_native",
    "update_status",
    "update_install",
    "update_relaunch",
];

/// Commands the **main** window may call: read and send, never decide.
pub const MAIN_WINDOW_COMMANDS: &[&str] = &[
    "device_status",
    "auth_login",
    "auth_status",
    "auth_sign_out",
    "chat_send",
    "runs_subscribe",
    "approvals_list",
    "approvals_review",
    "update_status",
    "update_install",
    "update_relaunch",
];

/// Commands the host-owned **approval** window may call: the decision, only.
pub const APPROVAL_WINDOW_COMMANDS: &[&str] = &["approvals_decide_native"];

/// Commands that must never exist on the IPC surface (B-P0-5).
pub const FORBIDDEN_IPC_COMMANDS: &[&str] = &["approve_task", "run_taught_action"];

/// The only surface this host speaks as. A webview that could claim another one
/// would be choosing which guard policy applies to it (plan §2.1).
pub const SURFACE: &str = "cowork";

/// `message.kind` values of the `POST /chat` union (plan §2.1).
const CHAT_MESSAGE_KINDS: &[&str] = &["text", "chip", "form", "confirm"];

/// `status` values `GET /approvals` accepts.
const APPROVAL_STATES: &[&str] = &["pending", "approved", "rejected"];

/// Decisions `POST /approvals/{id}/decide` accepts.
const DECISION_STATES: &[&str] = &["approved", "rejected"];

/// Event carrying a host-fetched approval row to the decision window.
pub const REVIEW_EVENT: &str = "cowork://review";

/// Read-only view of the device link, for the status card in the main window.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct DeviceStatus {
    /// `true` once the device is enrolled (T-8 + ADR-0066 `POST /devices/enroll`).
    pub linked: bool,
    /// Version of the signed policy pack currently applied, if any.
    pub policy_version: Option<u32>,
    /// Whether this build can run local effects at all. Mobile is a UI-only mode
    /// (ADR-0059 §1), so the UI hides "run on this machine" when it is `false`.
    pub local_runtime: bool,
}

/// Errors an IPC command may return. Serialized as a stable `code:detail`
/// string so the frontend can branch on the code without parsing prose.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum IpcError {
    /// The command exists in the surface but its implementation lands later.
    #[error("not_implemented:{task}")]
    NotImplemented { task: &'static str },
    /// No usable session. The webview shows the login button.
    #[error("not_authenticated")]
    NotAuthenticated,
    /// Called from a window that is not allowed to call it (B-P0-5).
    #[error("not_permitted:{0}")]
    NotPermitted(String),
    /// The webview sent something that does not match the contract.
    #[error("invalid_request:{0}")]
    InvalidRequest(String),
    #[error("{0}")]
    Http(#[from] HttpError),
    #[error("{0}")]
    Auth(#[from] AuthError),
    #[error("{0}")]
    Keychain(#[from] KeychainError),
    #[error("{0}")]
    Update(#[from] UpdateError),
    /// A host-side failure that is not the network's fault (window missing,
    /// blocking task cancelled).
    #[error("host:{0}")]
    Host(String),
}

impl Serialize for IpcError {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_string())
    }
}

impl IpcError {
    /// Machine-readable code, without the detail suffix.
    pub fn code(&self) -> &'static str {
        match self {
            Self::NotImplemented { .. } => "not_implemented",
            Self::NotAuthenticated => "not_authenticated",
            Self::NotPermitted(_) => "not_permitted",
            Self::InvalidRequest(_) => "invalid_request",
            Self::Http(inner) => inner.code(),
            Self::Auth(inner) => inner.code(),
            Self::Keychain(inner) => inner.code(),
            Self::Update(inner) => inner.code(),
            Self::Host(_) => "host",
        }
    }
}

/// Refuses a decision taken from anywhere but the host-owned window.
pub fn assert_decision_window(label: &str) -> Result<(), IpcError> {
    if label == APPROVAL_WINDOW {
        return Ok(());
    }
    Err(IpcError::NotPermitted(format!("window:{label}")))
}

/// Facts the host is accountable for in a `POST /chat` body.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChatFacts {
    pub kind: String,
    pub conversation_id: String,
}

/// Validates the parts of the chat request the host owns, leaving the rest of
/// the union to the webview (which also builds it for the plain-web bundle).
///
/// Checked here because the host is what turns these into a request: the surface
/// decides which guard policy applies, the conversation id is logged, and a
/// `confirm` without an idempotency key would let a double click start two runs.
pub fn validate_chat_body(
    body: &serde_json::Value,
    idempotency_key: Option<&str>,
) -> Result<ChatFacts, IpcError> {
    let object = body
        .as_object()
        .ok_or_else(|| IpcError::InvalidRequest("body_not_object".into()))?;
    match object.get("surface").and_then(|v| v.as_str()) {
        Some(SURFACE) => {}
        other => {
            return Err(IpcError::InvalidRequest(format!(
                "surface:{}",
                other.unwrap_or("missing")
            )));
        }
    }
    let conversation_id = object
        .get("conversation_id")
        .and_then(|v| v.as_str())
        .ok_or_else(|| IpcError::InvalidRequest("conversation_id_missing".into()))?;
    let conversation_id = safe_id("conversation_id", conversation_id)?;
    if let Some(turn) = object.get("turn_id").and_then(|v| v.as_str()) {
        safe_id("turn_id", turn)?;
    }
    let message = object
        .get("message")
        .and_then(|v| v.as_object())
        .ok_or_else(|| IpcError::InvalidRequest("message_missing".into()))?;
    let kind = message
        .get("kind")
        .and_then(|v| v.as_str())
        .ok_or_else(|| IpcError::InvalidRequest("message_kind_missing".into()))?;
    if !CHAT_MESSAGE_KINDS.contains(&kind) {
        return Err(IpcError::InvalidRequest(format!("message_kind:{kind}")));
    }
    if kind == "confirm" {
        let plan_hash = message
            .get("plan_hash")
            .and_then(|v| v.as_str())
            .unwrap_or_default();
        if plan_hash.is_empty() {
            return Err(IpcError::InvalidRequest("plan_hash_missing".into()));
        }
        if idempotency_key.unwrap_or_default().is_empty() {
            return Err(IpcError::InvalidRequest("idempotency_key_required".into()));
        }
    }
    Ok(ChatFacts {
        kind: kind.to_string(),
        conversation_id,
    })
}

/// Validates a `status` filter before it becomes a query parameter.
pub fn validate_state(value: Option<&str>, allowed: &[&str]) -> Result<Option<String>, IpcError> {
    match value {
        None => Ok(None),
        Some(state) if allowed.contains(&state) => Ok(Some(state.to_string())),
        Some(state) => Err(IpcError::InvalidRequest(format!("status:{state}"))),
    }
}

/// Opaque handle the webview uses to correlate stream events.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct StreamHandle {
    pub stream_id: String,
}

fn new_stream_id() -> String {
    let token = auth::random_token();
    format!("st_{}", &token[..12])
}

/// Forwards stream text to one webview window.
struct WebviewSink {
    app: tauri::AppHandle,
    window: &'static str,
}

impl ChunkSink for WebviewSink {
    fn chunk(&self, chunk: StreamChunk) {
        // An emit failure means the window is gone; the relay's end frame and the
        // host log already cover it, and there is nobody left to tell.
        let _ = self
            .app
            .emit_to(self.window, chat::STREAM_CHUNK_EVENT, chunk);
    }

    fn end(&self, end: StreamEnd) {
        let _ = self.app.emit_to(self.window, chat::STREAM_END_EVENT, end);
    }
}

/// Non-`tauri` view of `device_status`, so the logic is testable without a
/// webview.
pub fn device_status_impl() -> Result<DeviceStatus, IpcError> {
    Err(IpcError::NotImplemented { task: "T-8" })
}

/// `device_status` — read-only. Never mutates, never decides.
#[tauri::command]
pub fn device_status() -> Result<DeviceStatus, IpcError> {
    device_status_impl()
}

/// `auth_status` — session facts only; a token is never part of the answer.
#[tauri::command]
pub fn auth_status(state: tauri::State<'_, HostState>) -> AuthStatus {
    state.status()
}

/// `auth_sign_out` — forget the session in memory and in the keychain.
#[tauri::command]
pub fn auth_sign_out(state: tauri::State<'_, HostState>) -> Result<AuthStatus, IpcError> {
    state.sign_out()?;
    Ok(state.status())
}

/// `auth_login` — Authorization Code + PKCE (S256) in the system browser.
///
/// Tries the stored refresh token first so clicking "sign in" after a restart is
/// silent. The browser is only opened when there is nothing to renew.
#[tauri::command]
pub async fn auth_login(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
) -> Result<AuthStatus, IpcError> {
    // One renewal path for the keeper, the lazy bearer and this command, so a
    // dead credential is dropped in exactly one place.
    match state.renew().await {
        Ok(status) => return Ok(status),
        // Nothing stored, or the realm rejected what was stored: fall through to
        // the interactive flow. Any other failure (realm down, no network) is
        // reported rather than answered with a browser window that will fail
        // the same way.
        Err(IpcError::NotAuthenticated) => {}
        Err(IpcError::Auth(err)) if err.is_session_expired() => {}
        Err(err) => return Err(err),
    }

    let config = auth::OidcConfig::from_env()?;
    // The system browser resolves names with its own resolver, so the host's
    // DNS pin does not reach it. Checked before a tab is opened: a named error
    // with the remedy is actionable, a browser DNS page is not.
    if !auth::system_resolves(config.host(), config.port()) {
        return Err(AuthError::BrowserDns(auth::browser_dns_remedy(config.host())).into());
    }
    let client = auth::oidc_client(&config)?;

    let pkce = PkcePair::generate();
    let expected_state = auth::random_token();
    // Bind before opening the browser: the redirect must have somewhere to land.
    let redirect = LoopbackRedirect::bind()?;
    let redirect_uri = redirect.redirect_uri().to_string();
    let url = auth::authorize_url(&config, &pkce, &expected_state, &redirect_uri)?;

    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|e| AuthError::BrowserOpen(e.to_string()))?;

    // tiny_http blocks; keep it off the async runtime's worker threads.
    let code = tokio::task::spawn_blocking(move || redirect.wait_for_code(&expected_state))
        .await
        .map_err(|e| IpcError::Host(format!("callback_task:{e}")))??;

    let tokens =
        auth::exchange_code(&client, &config, &code, &pkce.verifier, &redirect_uri).await?;
    state.adopt(tokens)
}

/// `chat_send` — `POST /chat` with the bearer attached, relayed to the webview.
///
/// Returns as soon as the stream is open; frames arrive as
/// `cowork://stream-chunk` events carrying the handle's `stream_id`.
#[tauri::command]
pub async fn chat_send(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    body: serde_json::Value,
    idempotency_key: Option<String>,
) -> Result<StreamHandle, IpcError> {
    let facts = validate_chat_body(&body, idempotency_key.as_deref())?;
    let mut headers: Vec<(&'static str, String)> = Vec::new();
    if let Some(key) = idempotency_key.as_deref() {
        headers.push((
            "Idempotency-Key",
            safe_header_value("idempotency_key", key)?,
        ));
    }
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .stream_request(reqwest::Method::POST, &["chat"], &bearer, &headers)?
        .json(&body);
    let label = format!("chat.{}", facts.kind);
    let response = state.core().send(&label, request).await?;

    let stream_id = new_stream_id();
    let handle = StreamHandle {
        stream_id: stream_id.clone(),
    };
    let sink = WebviewSink {
        app,
        window: MAIN_WINDOW,
    };
    tauri::async_runtime::spawn(async move {
        // `relay` always emits an end frame, so a failure here is already
        // reported to the webview; nothing to add.
        let _ = chat::relay(&stream_id, response, &sink).await;
    });
    Ok(handle)
}

/// `runs_subscribe` — relay `GET /runs/{run_id}/events`, resuming from
/// `Last-Event-ID` when the webview reconnects (plan §2.6).
#[tauri::command]
pub async fn runs_subscribe(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    run_id: String,
    last_event_id: Option<String>,
) -> Result<StreamHandle, IpcError> {
    let run_id = safe_id("run_id", &run_id)?;
    let mut headers: Vec<(&'static str, String)> = Vec::new();
    if let Some(last) = last_event_id.as_deref() {
        headers.push(("Last-Event-ID", safe_header_value("last_event_id", last)?));
    }
    let bearer = state.bearer().await?;
    let request = state.core().stream_request(
        reqwest::Method::GET,
        &["runs", &run_id, "events"],
        &bearer,
        &headers,
    )?;
    let response = state.core().send("runs.events", request).await?;

    let stream_id = new_stream_id();
    let handle = StreamHandle {
        stream_id: stream_id.clone(),
    };
    let sink = WebviewSink {
        app,
        window: MAIN_WINDOW,
    };
    tauri::async_runtime::spawn(async move {
        let _ = chat::relay(&stream_id, response, &sink).await;
    });
    Ok(handle)
}

/// `approvals_list` — `GET /approvals?status=…`, read-only.
#[tauri::command]
pub async fn approvals_list(
    state: tauri::State<'_, HostState>,
    status: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let status = validate_state(status.as_deref(), APPROVAL_STATES)?;
    let bearer = state.bearer().await?;
    let mut request = state
        .core()
        .request(reqwest::Method::GET, &["approvals"], &bearer, &[])?;
    if let Some(state_filter) = status.as_deref() {
        request = request.query(&[("status", state_filter)]);
    }
    Ok(state.core().json("approvals.list", request).await?)
}

/// `approvals_review` — open the host-owned decision window for one approval.
///
/// The row is fetched **here**, from the core, and emitted to that window. The
/// caller supplies only an id, so a compromised main window cannot put its own
/// text in front of the person who decides.
#[tauri::command]
pub async fn approvals_review(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    approval_id: String,
) -> Result<(), IpcError> {
    let approval_id = safe_id("approval_id", &approval_id)?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(reqwest::Method::GET, &["approvals"], &bearer, &[])?
        .query(&[("status", "pending")]);
    let rows = state.core().json("approvals.review", request).await?;
    let row = find_approval(&rows, &approval_id)
        .ok_or_else(|| IpcError::InvalidRequest(format!("approval_not_pending:{approval_id}")))?;

    let window = app
        .get_webview_window(APPROVAL_WINDOW)
        .ok_or_else(|| IpcError::Host(format!("window_missing:{APPROVAL_WINDOW}")))?;
    app.emit_to(APPROVAL_WINDOW, REVIEW_EVENT, row)
        .map_err(|e| IpcError::Host(format!("emit:{e}")))?;
    window
        .show()
        .and_then(|()| window.set_focus())
        .map_err(|e| IpcError::Host(format!("window_show:{e}")))?;
    Ok(())
}

/// Picks one row out of a `GET /approvals` array by id.
pub fn find_approval(rows: &serde_json::Value, approval_id: &str) -> Option<serde_json::Value> {
    rows.as_array()?
        .iter()
        .find(|row| row.get("approval_id").and_then(|v| v.as_str()) == Some(approval_id))
        .cloned()
}

/// `approvals_decide_native` — `POST /approvals/{id}/decide`.
///
/// Reachable only from the host-owned `approval` window: by capability
/// (`capabilities/approval.json`) and, as a second lock, by the label check in
/// [`assert_decision_window`].
#[tauri::command]
pub async fn approvals_decide_native(
    window: tauri::Window,
    state: tauri::State<'_, HostState>,
    approval_id: String,
    status: String,
    comment: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    assert_decision_window(window.label())?;
    let approval_id = safe_id("approval_id", &approval_id)?;
    let status = validate_state(Some(status.as_str()), DECISION_STATES)?
        .ok_or_else(|| IpcError::InvalidRequest("status_missing".into()))?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &["approvals", &approval_id, "decide"],
            &bearer,
            &[],
        )?
        .json(&serde_json::json!({ "status": status, "comment": comment }));
    Ok(state.core().json("approvals.decide", request).await?)
}

/// `update_status` — read-only view of the update state.
///
/// No URL and no signature cross this boundary: the webview can render a
/// version and a note, never act on the feed itself.
#[tauri::command]
pub fn update_status(state: tauri::State<'_, updater::UpdateState>) -> UpdateStatus {
    state.status()
}

/// `update_install` — download and install the pending release.
///
/// Deliberately does NOT restart: B asked to be asked. The package is verified
/// against the public key pinned in `tauri.conf.json` before it can replace the
/// installed bundle, so the worst a tampered feed achieves is a failed install.
#[tauri::command]
pub async fn update_install(app: tauri::AppHandle) -> Result<String, IpcError> {
    Ok(updater::install(&app).await?)
}

/// `update_relaunch` — restart into the version just installed.
///
/// Separate from [`update_install`] so an update never interrupts work: the user
/// presses this when they are ready. `restart` does not return.
#[tauri::command]
pub fn update_relaunch(app: tauri::AppHandle) -> Result<(), IpcError> {
    let status = app.state::<updater::UpdateState>().status();
    if status.stage != updater::STAGE_READY {
        // Restarting without an installed package would just close the window
        // for no reason, which looks exactly like a crash.
        return Err(IpcError::InvalidRequest(format!(
            "no_update_installed:{}",
            status.stage
        )));
    }
    app.restart();
}

/// Rendered in the window title / logs; keeps the product name in one place.
pub struct ProductName;

impl fmt::Display for ProductName {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("RAI Cowork")
    }
}

/// Payload shape of a decision, documented for the webview side.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
pub struct DecisionRequest {
    pub approval_id: String,
    pub status: String,
    pub comment: Option<String>,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn chat_body(kind: &str, extra: serde_json::Value) -> serde_json::Value {
        let mut message = serde_json::json!({ "kind": kind });
        if let (Some(target), Some(source)) = (message.as_object_mut(), extra.as_object()) {
            for (key, value) in source {
                target.insert(key.clone(), value.clone());
            }
        }
        serde_json::json!({
            "surface": "cowork",
            "conversation_id": "conv_8f21ac9b",
            "turn_id": null,
            "message": message,
        })
    }

    #[test]
    fn device_status_fails_loud_instead_of_faking_a_link() {
        let err = device_status_impl().expect_err("skeleton must not answer");
        assert_eq!(err.code(), "not_implemented");
        assert_eq!(err.to_string(), "not_implemented:T-8");
    }

    #[test]
    fn ipc_error_serializes_as_a_stable_string() {
        let json = serde_json::to_string(&IpcError::NotImplemented { task: "T-8" })
            .expect("IpcError must serialize for the IPC boundary");
        assert_eq!(json, "\"not_implemented:T-8\"");
        assert_eq!(
            serde_json::to_string(&IpcError::NotAuthenticated).unwrap(),
            "\"not_authenticated\""
        );
    }

    #[test]
    fn device_status_payload_shape_is_snake_case_json() {
        let json = serde_json::to_string(&DeviceStatus {
            linked: false,
            policy_version: None,
            local_runtime: true,
        })
        .expect("DeviceStatus must serialize");
        assert_eq!(
            json,
            r#"{"linked":false,"policy_version":null,"local_runtime":true}"#
        );
    }

    #[test]
    fn the_decision_is_refused_from_every_window_but_the_host_one() {
        assert!(assert_decision_window(APPROVAL_WINDOW).is_ok());
        for label in [MAIN_WINDOW, "", "approval2", "Approval", "main "] {
            let err = assert_decision_window(label)
                .expect_err("only the host window may decide (B-P0-5)");
            assert_eq!(err.code(), "not_permitted");
        }
    }

    #[test]
    fn main_window_command_set_excludes_the_decision() {
        assert!(!MAIN_WINDOW_COMMANDS.contains(&"approvals_decide_native"));
        assert_eq!(APPROVAL_WINDOW_COMMANDS, &["approvals_decide_native"]);
        // Together the two sets are exactly the registered surface: a command
        // nobody can call is dead code, one in both sets breaks the split.
        let mut union: Vec<&str> = MAIN_WINDOW_COMMANDS
            .iter()
            .chain(APPROVAL_WINDOW_COMMANDS)
            .copied()
            .collect();
        union.sort_unstable();
        let mut registered: Vec<&str> = IPC_COMMANDS.to_vec();
        registered.sort_unstable();
        assert_eq!(union, registered);
    }

    #[test]
    fn forbidden_commands_are_absent_from_both_windows() {
        for forbidden in FORBIDDEN_IPC_COMMANDS {
            assert!(!IPC_COMMANDS.contains(forbidden));
            assert!(!MAIN_WINDOW_COMMANDS.contains(forbidden));
            assert!(!APPROVAL_WINDOW_COMMANDS.contains(forbidden));
        }
    }

    #[test]
    fn a_valid_text_turn_passes_validation() {
        let facts = validate_chat_body(
            &chat_body("text", serde_json::json!({ "text": "xin chào" })),
            None,
        )
        .expect("a text turn needs no idempotency key");
        assert_eq!(facts.kind, "text");
        assert_eq!(facts.conversation_id, "conv_8f21ac9b");
    }

    #[test]
    fn the_webview_cannot_claim_another_surface() {
        let mut body = chat_body("text", serde_json::json!({ "text": "hi" }));
        body["surface"] = serde_json::json!("kb_chat");
        let err = validate_chat_body(&body, None).expect_err("surface is the host's to assert");
        assert_eq!(err.code(), "invalid_request");
        assert_eq!(err.to_string(), "invalid_request:surface:kb_chat");

        body["surface"] = serde_json::Value::Null;
        assert_eq!(
            validate_chat_body(&body, None).unwrap_err().to_string(),
            "invalid_request:surface:missing"
        );
    }

    #[test]
    fn an_unknown_message_kind_is_refused_before_the_request_is_built() {
        let err = validate_chat_body(&chat_body("shell", serde_json::json!({})), None).unwrap_err();
        assert_eq!(err.to_string(), "invalid_request:message_kind:shell");
    }

    #[test]
    fn a_confirm_needs_both_a_plan_hash_and_an_idempotency_key() {
        let body = chat_body(
            "confirm",
            serde_json::json!({ "of_turn": "turn_a91c3f", "plan_hash": "sha256:7b9c", "decision": "approve" }),
        );
        // Missing key ⇒ a double click would start two runs.
        assert_eq!(
            validate_chat_body(&body, None).unwrap_err().to_string(),
            "invalid_request:idempotency_key_required"
        );
        assert!(validate_chat_body(&body, Some("idem-1")).is_ok());

        let no_hash = chat_body("confirm", serde_json::json!({ "of_turn": "turn_a91c3f" }));
        assert_eq!(
            validate_chat_body(&no_hash, Some("idem-1"))
                .unwrap_err()
                .to_string(),
            "invalid_request:plan_hash_missing"
        );
    }

    #[test]
    fn a_hostile_conversation_id_cannot_reach_the_url_builder() {
        let mut body = chat_body("text", serde_json::json!({ "text": "hi" }));
        body["conversation_id"] = serde_json::json!("../../admin");
        let err = validate_chat_body(&body, None).unwrap_err();
        assert_eq!(err.code(), "invalid_input");
    }

    #[test]
    fn malformed_bodies_are_named_not_guessed() {
        for (body, expected) in [
            (
                serde_json::json!("string"),
                "invalid_request:body_not_object",
            ),
            (
                serde_json::json!({ "surface": "cowork" }),
                "invalid_request:conversation_id_missing",
            ),
            (
                serde_json::json!({ "surface": "cowork", "conversation_id": "conv_1" }),
                "invalid_request:message_missing",
            ),
            (
                serde_json::json!({ "surface": "cowork", "conversation_id": "conv_1", "message": {} }),
                "invalid_request:message_kind_missing",
            ),
        ] {
            assert_eq!(
                validate_chat_body(&body, None).unwrap_err().to_string(),
                expected
            );
        }
    }

    #[test]
    fn state_filters_are_restricted_to_the_documented_values() {
        assert_eq!(
            validate_state(Some("pending"), APPROVAL_STATES).unwrap(),
            Some("pending".to_string())
        );
        assert_eq!(validate_state(None, APPROVAL_STATES).unwrap(), None);
        assert_eq!(
            validate_state(Some("'; DROP TABLE approvals"), APPROVAL_STATES)
                .unwrap_err()
                .code(),
            "invalid_request"
        );
        // A decision may only be one of two values — `pending` is not a decision.
        assert!(validate_state(Some("pending"), DECISION_STATES).is_err());
        assert!(validate_state(Some("rejected"), DECISION_STATES).is_ok());
    }

    #[test]
    fn find_approval_matches_by_id_only() {
        let rows = serde_json::json!([
            { "approval_id": "appr_1", "run_id": "run_1" },
            { "approval_id": "appr_2", "run_id": "run_2" },
        ]);
        assert_eq!(
            find_approval(&rows, "appr_2").unwrap()["run_id"],
            serde_json::json!("run_2")
        );
        assert!(find_approval(&rows, "appr_3").is_none());
        assert!(find_approval(&serde_json::json!({}), "appr_1").is_none());
    }

    #[test]
    fn stream_ids_are_unique_and_prefixed() {
        let a = new_stream_id();
        let b = new_stream_id();
        assert_ne!(a, b);
        assert!(a.starts_with("st_"), "{a}");
        assert_eq!(a.len(), 15);
    }

    #[test]
    fn product_name_is_rendered_from_one_place() {
        assert_eq!(ProductName.to_string(), "RAI Cowork");
    }
}
