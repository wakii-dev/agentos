//! "One session, two doors" — the reads and the live stream the Cowork window
//! needs to follow a teach session the Portal also has open (spec
//! teach-recorded-workflow-e2e R-1 / R-6 / R-16, D-13).
//!
//! Kept beside [`crate::ipc_teach`] (which owns the writes of a conversation)
//! rather than inside it, so neither file grows past its budget. The security
//! properties are the host's usual ones:
//!
//! * the webview passes **ids**, never paths or URLs; every id is validated
//!   before it becomes a URL path segment ([`crate::http::safe_id`]);
//! * every call goes through the ONE authenticated core client with the bearer
//!   the host holds — no second HTTP client;
//! * every `/teach/*` request names this door ([`teach::with_door`]);
//! * the event stream is relayed as raw text exactly like `runs_subscribe`, so
//!   the webview keeps the one frame parser and its `Last-Event-ID` resume point.
//!
//! [`profile_delete`] is the one local command here: it removes an isolated
//! Chrome profile this host created (S1-G D-8), never the person's own Chrome.

use serde::Deserialize;

use crate::chat;
use crate::http::{safe_header_value, safe_id};
use crate::ipc::{IpcError, StreamHandle, new_stream_id, webview_sink};
use crate::profiles::{ProfileSlot, is_profile_key};
use crate::teach;
use crate::{HostState, MAIN_WINDOW};

/// Highest page "Phiên dạy của tôi" asks for — a bound, not a business rule.
pub const MAX_PAGE: u32 = 10_000;

/// Validates the page of `GET /teach?mine=1` (1-based, as the route has it).
pub fn validate_page(page: Option<u32>) -> Result<u32, IpcError> {
    match page.unwrap_or(1) {
        p @ 1..=MAX_PAGE => Ok(p),
        p => Err(IpcError::InvalidRequest(format!("page:{p}"))),
    }
}

/// A test replay id: `^etr_[0-9a-f]{8,32}$` (contract `DeviceTestReplay.test_replay_id`).
pub fn validate_test_replay_id(value: &str) -> Result<String, IpcError> {
    let hex = value.strip_prefix("etr_").unwrap_or_default();
    let ok = (8..=32).contains(&hex.len())
        && hex
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b));
    if !ok {
        return Err(IpcError::InvalidRequest("test_replay_id".into()));
    }
    Ok(value.to_string())
}

/// What "Chạy thử" sends (`DeviceTestReplayCreate`, the fields this door uses).
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct TestReplayStartInput {
    pub teach_session_id: String,
    pub step_key: String,
    pub recording_id: String,
}

impl TestReplayStartInput {
    /// Each field becomes part of a request signed with the user's bearer.
    pub fn validated(self) -> Result<Self, IpcError> {
        Ok(Self {
            teach_session_id: safe_id("teach_session_id", &self.teach_session_id)?,
            step_key: safe_id("step_key", &self.step_key)?,
            recording_id: safe_id("recording_id", &self.recording_id)?,
        })
    }
}

/// Validates the key of an isolated profile to delete. The person's own Chrome
/// (the default profile) has no key and is never this host's to delete.
pub fn validate_profile_key(key: &str) -> Result<String, IpcError> {
    let key = key.trim();
    if key.is_empty() || key.eq_ignore_ascii_case("default") {
        return Err(IpcError::InvalidRequest(
            "profile_default_not_deletable".into(),
        ));
    }
    if !is_profile_key(key) {
        return Err(IpcError::InvalidRequest("profile_key".into()));
    }
    Ok(key.to_string())
}

/// `GET` one core path as JSON, with the bearer (and the door when `door`).
async fn get_json(
    state: &HostState,
    label: &str,
    segments: &[&str],
    door: bool,
) -> Result<serde_json::Value, IpcError> {
    let bearer = state.bearer().await?;
    let headers = if door {
        teach::with_door(&[])
    } else {
        Vec::new()
    };
    let request = state
        .core()
        .request(reqwest::Method::GET, segments, &bearer, &headers)?;
    Ok(state.core().json(label, request).await?)
}

/// `teach_sessions_mine` — `GET /teach?mine=1&page=…` ("Phiên dạy của tôi").
#[tauri::command]
pub async fn teach_sessions_mine(
    state: tauri::State<'_, HostState>,
    page: Option<u32>,
) -> Result<serde_json::Value, IpcError> {
    let page = validate_page(page)?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::GET,
            &[teach::TEACH_PREFIX],
            &bearer,
            &teach::with_door(&[]),
        )?
        .query(&[("mine", "1".to_string()), ("page", page.to_string())]);
    Ok(state.core().json("teach.mine", request).await?)
}

/// `teach_session_get` — `GET /teach/{id}`, what the window hydrates from.
#[tauri::command]
pub async fn teach_session_get(
    state: tauri::State<'_, HostState>,
    session_id: String,
) -> Result<serde_json::Value, IpcError> {
    let segments = teach::session_segments(&safe_id("session_id", &session_id)?);
    let segs: Vec<&str> = segments.iter().map(String::as_str).collect();
    get_json(&state, "teach.get", &segs, true).await
}

/// `teach_events_subscribe` — relay `GET /teach/{id}/events`, resuming from
/// `Last-Event-ID` when the webview reconnects. Same shape as `runs_subscribe`.
#[tauri::command]
pub async fn teach_events_subscribe(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    session_id: String,
    last_event_id: Option<String>,
) -> Result<StreamHandle, IpcError> {
    let session_id = safe_id("session_id", &session_id)?;
    let mut headers: Vec<(&'static str, String)> = Vec::new();
    if let Some(last) = last_event_id.as_deref() {
        headers.push(("Last-Event-ID", safe_header_value("last_event_id", last)?));
    }
    let bearer = state.bearer().await?;
    let segments = teach::events_segments(&session_id);
    let request = state.core().stream_request(
        reqwest::Method::GET,
        &segments.iter().map(String::as_str).collect::<Vec<_>>(),
        &bearer,
        &teach::with_door(&headers),
    )?;
    let response = state.core().send("teach.events", request).await?;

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

/// `teach_step_recordings` — `GET /devices/recordings/sessions/{id}`: which
/// recording each machine step of the session is bound to.
#[tauri::command]
pub async fn teach_step_recordings(
    state: tauri::State<'_, HostState>,
    session_id: String,
) -> Result<serde_json::Value, IpcError> {
    let session_id = safe_id("session_id", &session_id)?;
    let segs = ["devices", "recordings", "sessions", session_id.as_str()];
    get_json(&state, "teach.step_recordings", &segs, false).await
}

/// `recording_steps_get` — `GET /recordings/{id}/steps` (read-only here).
#[tauri::command]
pub async fn recording_steps_get(
    state: tauri::State<'_, HostState>,
    recording_id: String,
) -> Result<serde_json::Value, IpcError> {
    let recording_id = safe_id("recording_id", &recording_id)?;
    let segs = ["recordings", recording_id.as_str(), "steps"];
    get_json(&state, "recordings.steps", &segs, false).await
}

/// `test_replay_start` — `POST /devices/test-replays` ("Chạy thử"). Carries the
/// door: the replay's `test_replay.*` events belong to the teach session.
#[tauri::command]
pub async fn test_replay_start(
    state: tauri::State<'_, HostState>,
    input: TestReplayStartInput,
) -> Result<serde_json::Value, IpcError> {
    let input = input.validated()?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &["devices", "test-replays"],
            &bearer,
            &teach::with_door(&[]),
        )?
        .json(&serde_json::json!({
            "teach_session_id": input.teach_session_id,
            "step_key": input.step_key,
            "recording_id": input.recording_id,
        }));
    Ok(state.core().json("test_replay.start", request).await?)
}

/// `test_replay_get` — `GET /devices/test-replays/{id}`.
#[tauri::command]
pub async fn test_replay_get(
    state: tauri::State<'_, HostState>,
    test_replay_id: String,
) -> Result<serde_json::Value, IpcError> {
    let id = validate_test_replay_id(&test_replay_id)?;
    let segs = ["devices", "test-replays", id.as_str()];
    get_json(&state, "test_replay.get", &segs, false).await
}

/// `run_summary_get` — `GET /runs/{id}/summary`, behind a `run_result` event.
#[tauri::command]
pub async fn run_summary_get(
    state: tauri::State<'_, HostState>,
    run_id: String,
) -> Result<serde_json::Value, IpcError> {
    let run_id = safe_id("run_id", &run_id)?;
    let segs = ["runs", run_id.as_str(), "summary"];
    get_json(&state, "runs.summary", &segs, false).await
}

/// `run_activity_get` — `GET /runs/{id}/activity`: what a live run is doing, in one line.
#[tauri::command]
pub async fn run_activity_get(
    state: tauri::State<'_, HostState>,
    run_id: String,
) -> Result<serde_json::Value, IpcError> {
    let run_id = safe_id("run_id", &run_id)?;
    let segs = ["runs", run_id.as_str(), "activity"];
    get_json(&state, "runs.activity", &segs, false).await
}

/// Deletes one isolated profile, refusing the default one and a profile whose
/// Chrome is still connected (its files are in use; the person closes that
/// window first). A key with no directory is not an error.
pub fn delete_profile(
    store: Option<crate::profiles::ProfileStore>,
    connected: impl Fn(&ProfileSlot) -> bool,
    key: &str,
) -> Result<(), IpcError> {
    let key = validate_profile_key(key)?;
    let store = store.ok_or_else(|| IpcError::Host("profiles_root_unset".into()))?;
    if connected(&ProfileSlot::Isolated(key.clone())) {
        return Err(IpcError::InvalidRequest("profile_in_use".into()));
    }
    store.delete(&key).map_err(IpcError::Host)
}

/// `profile_delete` — "Xoá hồ sơ": remove an isolated profile (cookies,
/// history, the extension's state) so the next run signs in from scratch.
#[tauri::command]
pub fn profile_delete(state: tauri::State<'_, HostState>, key: String) -> Result<(), IpcError> {
    let device = state.device();
    let bridge = device.bridge();
    delete_profile(
        device.profile_host().store(),
        |slot| bridge.is_connected_in(slot),
        &key,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_page_is_bounded_and_defaults_to_one() {
        assert_eq!(validate_page(None).unwrap(), 1);
        assert_eq!(validate_page(Some(3)).unwrap(), 3);
        for bad in [0, MAX_PAGE + 1] {
            assert_eq!(
                validate_page(Some(bad)).unwrap_err().code(),
                "invalid_request"
            );
        }
    }

    #[test]
    fn a_test_replay_id_must_match_the_contract() {
        assert!(validate_test_replay_id("etr_0123abcd").is_ok());
        assert!(validate_test_replay_id(&format!("etr_{}", "f".repeat(32))).is_ok());
        for bad in [
            "",
            "etr_",
            "etr_0123abc",
            "etr_0123ABCD",
            "run_0123abcd",
            "etr_0123abcd/../x",
            &format!("etr_{}", "f".repeat(33)),
        ] {
            assert!(validate_test_replay_id(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn a_test_replay_input_is_validated_field_by_field() {
        let ok = TestReplayStartInput {
            teach_session_id: "ts_1".into(),
            step_key: "fetch_0".into(),
            recording_id: "rec_1".into(),
        };
        assert_eq!(ok.clone().validated().unwrap(), ok);
        let bad = TestReplayStartInput {
            recording_id: "../x".into(),
            ..ok
        };
        assert_eq!(bad.validated().unwrap_err().code(), "invalid_input");
        // The webview sends the contract's snake_case field names.
        let parsed: TestReplayStartInput = serde_json::from_value(serde_json::json!({
            "teach_session_id": "ts_1", "step_key": "s", "recording_id": "r"
        }))
        .unwrap();
        assert_eq!(parsed.step_key, "s");
    }

    #[test]
    fn the_default_profile_is_never_deletable() {
        for key in ["", "  ", "default", "DEFAULT"] {
            assert_eq!(
                validate_profile_key(key).unwrap_err().to_string(),
                "invalid_request:profile_default_not_deletable"
            );
        }
        for key in ["../x", "a".repeat(63).as_str(), "A".repeat(64).as_str()] {
            assert_eq!(
                validate_profile_key(key).unwrap_err().to_string(),
                "invalid_request:profile_key"
            );
        }
        assert!(validate_profile_key(&"a".repeat(64)).is_ok());
    }

    #[test]
    fn delete_removes_only_an_idle_isolated_profile() {
        let root = std::env::temp_dir().join(format!("cowork-pd-{}", new_stream_id()));
        let store = crate::profiles::ProfileStore::new(root.clone());
        let key = "b".repeat(64);
        let dir = store.ensure(&key).unwrap();
        let other = store.ensure(&"c".repeat(64)).unwrap();

        // Its Chrome is connected ⇒ refused, nothing removed.
        let err = delete_profile(Some(store.clone()), |_| true, &key).unwrap_err();
        assert_eq!(err.to_string(), "invalid_request:profile_in_use");
        assert!(dir.exists());

        delete_profile(Some(store.clone()), |_| false, &key).unwrap();
        assert!(!dir.exists());
        assert!(other.exists(), "only the named profile goes");
        // Already gone ⇒ still fine.
        delete_profile(Some(store.clone()), |_| false, &key).unwrap();
        // Before the root is known ⇒ named, not guessed.
        assert_eq!(
            delete_profile(None, |_| false, &key).unwrap_err().code(),
            "host"
        );
        let _ = std::fs::remove_dir_all(root);
    }
}
