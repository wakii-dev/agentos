//! Device commands — "Liên kết máy này", and recording in the user's own tab.
//!
//! Enrolment is two calls against the contract in
//! `contracts/openapi/agentos-core.yaml`: mint a pairing invitation for this
//! machine, then redeem it with a proof of possession of the device key. Both
//! ride the signed-in user's own token, which is why Cowork can do it with one
//! button instead of a code the user copies from the portal — and a deep link
//! from the portal lands in the same place
//! ([`crate::device::pairing_code_from_deep_link`]).
//!
//! Nothing here hands the webview a credential: [`crate::runtime::DeviceStatus`]
//! is what it gets back, and the device key never leaves the keychain.

use crate::device::{self, DeviceLink, OsInfo};
use crate::ipc::IpcError;
use crate::jobs;
use crate::runtime::DeviceStatus;
use crate::{HostState, supervisor};

/// `device_status` — read-only view of this machine.
#[tauri::command]
pub fn device_status(state: tauri::State<'_, HostState>) -> DeviceStatus {
    state.device().status()
}

/// `device_link` — "Liên kết máy này".
///
/// `pairing_code` is set when the flow started from a portal deep link; left
/// empty, this host mints its own invitation first.
#[tauri::command]
pub async fn device_link(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    display_name: Option<String>,
    pairing_code: Option<String>,
) -> Result<DeviceStatus, IpcError> {
    let bearer = state.bearer().await?;
    let name = display_name
        .map(|n| n.trim().chars().take(64).collect::<String>())
        .filter(|n| !n.is_empty())
        .unwrap_or_else(device::suggested_display_name);

    // 1. The pairing token: either the code the portal issued, or a fresh
    //    invitation for this machine.
    let token = match pairing_code {
        Some(raw) if !raw.trim().is_empty() => raw.trim().to_string(),
        _ => {
            let request = state
                .core()
                .request(
                    reqwest::Method::POST,
                    &["devices", "pairings"],
                    &bearer,
                    &[],
                )?
                .json(&serde_json::json!({ "display_name": name }));
            let pairing = state.core().json("devices.pairing", request).await?;
            // The route answers with a deep link; the code inside it is the
            // token. Reading it through the same parser the deep-link handler
            // uses keeps one definition of "where the code lives".
            let link = pairing
                .get("deep_link")
                .and_then(|v| v.as_str())
                .ok_or_else(|| IpcError::InvalidRequest("pairing_deep_link_missing".into()))?;
            device::pairing_code_from_deep_link(link)?
        }
    };

    // 2. Redeem it with a proof of possession of this machine's key.
    // The key lives in the keychain and is loaded through the runtime, which
    // owns the store — the command never reaches for a secret store itself.
    let key = state.device().key()?;
    let sub = state.subject().ok_or(IpcError::NotAuthenticated)?;
    let proof = key.sign_b64(&device::enroll_proof_payload(&token, &sub));
    let request = state
        .core()
        .request(reqwest::Method::POST, &["devices", "enroll"], &bearer, &[])?
        .json(&serde_json::json!({
            "pairing_token": token,
            "pubkey_ed25519": key.public_b64(),
            "proof": proof,
            "os_info": OsInfo::current(env!("CARGO_PKG_VERSION")),
        }));
    let body = state.core().json("devices.enroll", request).await?;
    let mut link = DeviceLink::from_enroll_response(&body, state.core().config().host())?;
    link.owner = Some(sub.clone());
    let active = link.is_active();
    state.device().adopt(link)?;

    // 3. Attach, so the machine shows as online without the user doing anything
    //    else. A device still `pending` approval does not dial yet.
    if active {
        supervisor::spawn(app);
    }
    Ok(state.device().status())
}

/// `device_unlink` — "Huỷ liên kết": revoke this machine, stop its channel,
/// then forget it locally.
///
/// Forgetting locally is not enough (TD-0598): the registration would stay
/// `active` on the server with a live socket, and the supervisor would keep the
/// old channel, so a re-link could not start a new one. So, in this order:
///
/// 1. `PATCH /devices/{id}` `status=revoked` with the person's own token — the
///    route lets an owner revoke their own machine with `devices.link`, in one
///    transaction with cancelling its queued work and denying the credential.
///    The audit trail stays on the server; revoking does not delete it. If the
///    server cannot be reached, nothing changes here and the error is shown, so
///    a machine is never "unlinked" on the laptop while still active upstream.
/// 2. [`supervisor::stop`] — the socket closes now, rather than at the
///    gateway's next presence check; running jobs are aborted.
/// 3. Forget the link **and** the key, so re-linking enrols a new device rather
///    than resurrecting the revoked one.
#[tauri::command]
pub async fn device_unlink(state: tauri::State<'_, HostState>) -> Result<DeviceStatus, IpcError> {
    if let Some(link) = state.device().link() {
        let bearer = state.bearer().await?;
        let device_id = crate::http::safe_id("device_id", &link.device_id)?;
        let request = state
            .core()
            .request(
                reqwest::Method::PATCH,
                &["devices", &device_id],
                &bearer,
                &[],
            )?
            .json(&unlink_revoke_body());
        if let Err(err) = state.core().json("devices.unlink", request).await
            && !already_gone(&err)
        {
            return Err(err.into());
        }
    }
    supervisor::stop();
    state.device().forget()?;
    Ok(state.device().status())
}

/// The body of the self-revoke an unlink sends.
fn unlink_revoke_body() -> serde_json::Value {
    serde_json::json!({ "status": "revoked", "reason": "unlinked_from_cowork" })
}

/// A 404 means the server no longer has this machine for this person (already
/// removed): there is nothing left to revoke, so the local unlink goes ahead.
fn already_gone(err: &crate::http::HttpError) -> bool {
    matches!(err, crate::http::HttpError::Status { status: 404, .. })
}

/// `device_jobs_waiting` — shifts that stopped and need this person.
///
/// `GET /devices/jobs/waiting` (`services/api/routes_devices.py`). This is what
/// the window shows next to "Tôi đã đăng nhập": a job degraded with
/// `login_required` is waiting, not failed, so it must be visible after the
/// notification has gone.
#[tauri::command]
pub async fn device_jobs_waiting(
    state: tauri::State<'_, HostState>,
) -> Result<serde_json::Value, IpcError> {
    let bearer = state.bearer().await?;
    let request = state.core().request(
        reqwest::Method::GET,
        &["devices", "jobs", "waiting"],
        &bearer,
        &[],
    )?;
    Ok(state.core().json("devices.jobs.waiting", request).await?)
}

/// `device_job_retry` — "Tôi đã đăng nhập", carry on (DE O-4).
///
/// `POST /devices/jobs/{job_id}/retry`: the pin to the previous machine is
/// cleared and the job goes back in the outbox, so the shift continues from
/// where it stopped instead of re-running the steps that already succeeded.
#[tauri::command]
pub async fn device_job_retry(
    state: tauri::State<'_, HostState>,
    job_id: String,
) -> Result<serde_json::Value, IpcError> {
    let job_id = crate::http::safe_id("job_id", &job_id)?;
    let bearer = state.bearer().await?;
    let request = state.core().request(
        reqwest::Method::POST,
        &["devices", "jobs", &job_id, "retry"],
        &bearer,
        &[],
    )?;
    Ok(state.core().json("devices.jobs.retry", request).await?)
}

/// `record_save` — persist steps recorded on this machine as a skill recording.
///
/// Two doors, one command, chosen by whether the recording already exists:
///
/// * **no `recording_id`** — `POST /devices/recordings`
///   (`services/api/routes_device_recordings.py`): the first save of a recording
///   made in the user's own tab. The server creates the `skill_recordings` row
///   from these steps and starts no browser, which is what makes it usable from
///   here at all — `POST /{skill_id}/recordings/start` would spin up a
///   server-side recorder, the opposite of recording in the session the person
///   is already signed in to.
/// * **with `recording_id`** — `PUT /{skill_id}/recordings/{recording_id}`, the
///   existing Step-Editor save, so re-saving a recording the Portal created
///   keeps the same copy-on-write rule (an `active` recording forks into a new
///   draft version rather than being edited in place).
///
/// The owner is optional **here** because the server owns that rule: a recording
/// belongs either to a published `skill_id` or to the provisional pair
/// `source_key` + `team_session_id` (`chk_skill_recordings_owner`). "Ghi thao
/// tác" on the Máy này tab has no skill yet — the person records first and
/// attaches afterwards — so it sends the provisional pair, and the Step Editor
/// sends `skill_id`. Re-implementing the exactly-one-owner check on the machine
/// would be a second copy of a rule that is already enforced where the row is
/// written; the host forwards and lets the `400` come back.
///
/// Either way the response carries the `recording_id` to follow, so it is
/// returned as-is.
///
/// `teach_step` is set when the recording answers a teach step's request
/// (`rai-cowork://record?…`, R-4): the body then names `teach_session_id` +
/// `step_key` and the server binds the recording to that step. It replaces the
/// provisional pair rather than joining it (the route refuses both together).
///
/// `effect` (TD-0674) is the extension's `read`/`write` classification, sent
/// in either body; absent ⇒ omitted, which the server treats as write.
// Flat IPC arguments are the command's contract with the webview; grouping them
// into a struct would change every existing caller's payload.
#[allow(clippy::too_many_arguments)]
#[tauri::command]
pub async fn record_save(
    state: tauri::State<'_, HostState>,
    skill_id: Option<String>,
    recording_id: Option<String>,
    source_key: Option<String>,
    team_session_id: Option<String>,
    teach_step: Option<crate::ipc_links::TeachStepRef>,
    name: Option<String>,
    steps: serde_json::Value,
    effect: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let steps = jobs::validate_recorded_steps(&steps)?;
    let effect = crate::recording::validated_effect(effect)?;
    let trimmed = |value: Option<String>| {
        value
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty())
    };
    let skill_id = trimmed(skill_id);
    let existing = trimmed(recording_id);
    let bearer = state.bearer().await?;
    let request = match existing {
        Some(id) => {
            // The Step-Editor door is addressed by skill: there is no
            // skill-less variant of that path, so say so instead of building a
            // URL with an empty segment.
            let skill = crate::http::safe_id(
                "skill_id",
                skill_id
                    .as_deref()
                    .ok_or_else(|| IpcError::InvalidRequest("record_save_needs_skill_id".into()))?,
            )?;
            let id = crate::http::safe_id("recording_id", &id)?;
            state
                .core()
                .request(
                    reqwest::Method::PUT,
                    &[&skill, "recordings", &id],
                    &bearer,
                    &[],
                )?
                .json(&crate::recording::update_body(steps, effect))
        }
        None => {
            let body = new_recording_body(
                steps,
                skill_id.as_deref(),
                RecordingOwner {
                    source_key: trimmed(source_key),
                    team_session_id: trimmed(team_session_id),
                    teach_step,
                },
                trimmed(name),
            )?;
            state
                .core()
                .request(
                    reqwest::Method::POST,
                    &["devices", "recordings"],
                    &bearer,
                    &[],
                )?
                .json(&crate::recording::with_effect(body, effect))
        }
    };
    Ok(state.core().json("recording.save", request).await?)
}

/// Who a new machine recording belongs to, besides a published skill.
#[derive(Debug, Default)]
pub struct RecordingOwner {
    /// Provisional pair for a free recording ("Ghi thao tác", no teach link).
    pub source_key: Option<String>,
    pub team_session_id: Option<String>,
    /// The teach step that asked for this recording (R-4).
    pub teach_step: Option<crate::ipc_links::TeachStepRef>,
}

/// The `POST /devices/recordings` body (contract: stage-1b handoff §2.1).
///
/// A teach step sends `teach_session_id` + `step_key` and NOT `team_session_id`
/// — the route answers 400 when both name a session; `source_key` stays
/// optional (the server defaults it to `step_key` so a re-record versions up).
pub fn new_recording_body(
    steps: Vec<serde_json::Value>,
    skill_id: Option<&str>,
    owner: RecordingOwner,
    name: Option<String>,
) -> Result<serde_json::Map<String, serde_json::Value>, IpcError> {
    use serde_json::Value;
    let mut body = serde_json::Map::new();
    body.insert("steps".into(), Value::Array(steps));
    if let Some(skill) = skill_id {
        let skill = crate::http::safe_id("skill_id", skill)?;
        body.insert("skill_id".into(), Value::String(skill));
    }
    if let Some(key) = owner.source_key {
        body.insert("source_key".into(), Value::String(key));
    }
    match (owner.teach_step, owner.team_session_id) {
        (Some(_), Some(_)) => {
            return Err(IpcError::InvalidRequest("record_save_two_sessions".into()));
        }
        (Some(step), None) => {
            let step = step.validated()?;
            body.insert(
                "teach_session_id".into(),
                Value::String(step.teach_session_id),
            );
            body.insert("step_key".into(), Value::String(step.step_key));
        }
        (None, Some(session)) => {
            body.insert("team_session_id".into(), Value::String(session));
        }
        (None, None) => {}
    }
    if let Some(label) = name {
        // The route caps `name` at 200 characters (422 above it). A teach save
        // names the step ("Ghi cho bước: <label ≤ 200> — <host>"), so a long step
        // label would otherwise make the whole save fail after the recording.
        let label: String = label.chars().take(MAX_RECORDING_NAME_CHARS).collect();
        body.insert("name".into(), Value::String(label));
    }
    Ok(body)
}

/// `DeviceRecordingCreateBody.name` (`max_length=200`, counted in characters).
const MAX_RECORDING_NAME_CHARS: usize = 200;

#[cfg(test)]
mod tests {
    #[test]
    fn an_unlink_revokes_on_the_server_and_only_a_404_is_already_done() {
        // TD-0598. RED when the unlink stops sending the revoke body, or treats
        // every server error as "already gone" (a local-only unlink again).
        let body = super::unlink_revoke_body();
        assert_eq!(body["status"], "revoked");
        assert_eq!(body["reason"], "unlinked_from_cowork");
        use crate::http::HttpError;
        let status = |status| HttpError::Status {
            status,
            detail: "x".into(),
        };
        assert!(super::already_gone(&status(404)));
        assert!(!super::already_gone(&status(403)));
        assert!(!super::already_gone(&status(500)));
        assert!(!super::already_gone(&HttpError::Transport("dns".into())));
    }

    #[test]
    fn a_refused_record_start_is_an_error_not_a_recording() {
        assert!(super::record_start_outcome(Some("started"), None).is_ok());
        let refused =
            super::record_start_outcome(Some("failed"), Some("no_active_tab")).unwrap_err();
        assert_eq!(
            refused.to_string(),
            "invalid_request:record_failed:no_active_tab"
        );
        assert!(
            super::record_start_outcome(None, None).is_err(),
            "no status is not a start"
        );
    }

    use super::*;

    #[test]
    fn a_long_step_label_never_breaks_the_save() {
        // RED without the cap: the route answers 422 for a name over 200
        // characters and the recording made for the step is not saved.
        let label = format!("Ghi cho bước: {} — portal.example.test", "Đ".repeat(200));
        let body = new_recording_body(vec![], None, RecordingOwner::default(), Some(label))
            .expect("a save");
        assert_eq!(body["name"].as_str().expect("name").chars().count(), 200);
    }

    #[test]
    fn a_teach_recording_is_saved_for_its_step() {
        // RED when `teach_step` is dropped: the recording lands as a free,
        // provisional one keyed by the capture id, and the teach step that asked
        // for it never learns it was recorded (R-4).
        let body = new_recording_body(
            vec![serde_json::json!({"action": "navigate"})],
            None,
            RecordingOwner {
                teach_step: Some(crate::ipc_links::TeachStepRef {
                    teach_session_id: "ts_7f3a".into(),
                    step_key: "tai_mst_1".into(),
                }),
                ..RecordingOwner::default()
            },
            Some("Ghi cho bước: Tải tờ khai".into()),
        )
        .expect("a teach save");
        assert_eq!(body["teach_session_id"], "ts_7f3a");
        assert_eq!(body["step_key"], "tai_mst_1");
        assert!(!body.contains_key("team_session_id"));
        assert!(!body.contains_key("source_key"), "the server defaults it");

        // The free recording keeps the provisional pair.
        let free = new_recording_body(
            vec![],
            None,
            RecordingOwner {
                source_key: Some("portal.vn".into()),
                team_session_id: Some("rec_capture_1".into()),
                teach_step: None,
            },
            None,
        )
        .unwrap();
        assert_eq!(free["team_session_id"], "rec_capture_1");
        assert!(!free.contains_key("teach_session_id"));

        // Both sessions at once, or a hostile step key: refused before the wire.
        let both = RecordingOwner {
            team_session_id: Some("x".into()),
            teach_step: Some(crate::ipc_links::TeachStepRef {
                teach_session_id: "ts".into(),
                step_key: "s".into(),
            }),
            ..RecordingOwner::default()
        };
        assert!(new_recording_body(vec![], None, both, None).is_err());
        let hostile = RecordingOwner {
            teach_step: Some(crate::ipc_links::TeachStepRef {
                teach_session_id: "ts".into(),
                step_key: "a/b".into(),
            }),
            ..RecordingOwner::default()
        };
        assert!(new_recording_body(vec![], None, hostile, None).is_err());
    }

    #[test]
    fn record_start_always_asks_for_a_new_tab() {
        // RED when `new_tab` is dropped: the extension falls back to "the
        // active tab of the last-focused window" (G-1) — usually a chrome://
        // page or the wrong tab entirely.
        let blank = record_start_body(None);
        assert_eq!(blank.get("new_tab"), Some(&serde_json::json!(true)));
        assert!(!blank.contains_key("start_url"), "blank ⇒ an empty new tab");
        let with_url = record_start_body(Some("https://hoadondientu.gdt.gov.vn/".into()));
        assert_eq!(with_url.get("new_tab"), Some(&serde_json::json!(true)));
        assert_eq!(
            with_url.get("start_url"),
            Some(&serde_json::json!("https://hoadondientu.gdt.gov.vn/"))
        );
    }

    #[test]
    fn an_early_ended_recording_tells_the_window_why() {
        // UI contract: `notice` only when there is one; today's shape otherwise.
        assert_eq!(
            crate::recording::record_stop_success(serde_json::json!([]), None, None),
            serde_json::json!({ "status": "success", "steps": [] })
        );
        assert_eq!(
            crate::recording::record_stop_success(
                serde_json::json!([]),
                Some("tab_closed".into()),
                None
            ),
            serde_json::json!({ "status": "success", "steps": [], "notice": "tab_closed" })
        );
    }

    #[test]
    fn a_recording_may_start_on_the_page_the_person_is_already_looking_at() {
        // RED when `start_url` becomes required again. The card says "Trang bắt
        // đầu (không bắt buộc)" and the extension records the current tab when
        // no URL is sent, so a blank field must mean "no URL", not a refusal —
        // the webview's mocked tests cannot see this boundary.
        for blank in [None, Some(""), Some("   ")] {
            assert_eq!(
                validate_start_url(blank).expect("a blank start url is legitimate"),
                None,
                "{blank:?}"
            );
        }
    }

    #[test]
    fn a_start_url_is_trimmed_and_must_be_a_web_url() {
        assert_eq!(
            validate_start_url(Some("  https://hoadondientu.gdt.gov.vn/  ")).unwrap(),
            Some("https://hoadondientu.gdt.gov.vn/".to_string())
        );
        // The device E2E serves a local portal over plain http.
        assert_eq!(
            validate_start_url(Some("http://127.0.0.1:8099/")).unwrap(),
            Some("http://127.0.0.1:8099/".to_string())
        );
        for (hostile, expected) in [
            (
                "javascript:alert(1)",
                "invalid_request:start_url_scheme:javascript",
            ),
            (
                "file:///Users/an/.ssh/id_ed25519",
                "invalid_request:start_url_scheme:file",
            ),
            ("not a url", "invalid_request:start_url_invalid"),
        ] {
            assert_eq!(
                validate_start_url(Some(hostile)).unwrap_err().to_string(),
                expected,
                "{hostile}"
            );
        }
    }
}

/// `record_start` — "ghi thao tác" in the user's own browser session.
///
/// Mode B (the session the user is already signed in to) — so the OTP the
/// portal asks for is typed by the person, in their own tab, and no cookie ever
/// reaches the server.
///
/// `start_url` is **optional**, which is what the card promises ("Trang bắt đầu
/// (không bắt buộc)") and what the extension implements (no `start_url` ⇒ record
/// the page the person is already on). It used to be a required `String`, so the
/// common case — open the page, then press record — failed with
/// `start_url_invalid` on an empty field; the webview's mocked tests could not
/// see it because the refusal is on this side of the boundary.
#[tauri::command]
pub async fn record_start(
    state: tauri::State<'_, HostState>,
    start_url: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let start_url = validate_start_url(start_url.as_deref())?;
    let bridge = state.device().bridge();
    // Browser not running (or its extension not yet connected) ⇒ open it and
    // wait for the bridge, instead of "chưa nối tiện ích" (spec
    // `cowork-recording-reliability` R-1/R-4).
    crate::recording::ensure_extension_connected(
        || bridge.is_connected(),
        // Not connected here, so the browser to open is the one whose
        // extension connected last (R-12), else the channel's order.
        || crate::recording::launch_browser(bridge.last_browser()),
        crate::recording::EXTENSION_WAIT,
        crate::recording::EXTENSION_POLL,
    )
    .await?;
    state.device().record_progress().reset();
    let frame = bridge
        .request("record.start", record_start_body(start_url))
        .await?;
    record_start_outcome(frame.str_field("status"), frame.str_field("reason"))?;
    Ok(serde_json::json!({
        "status": "started",
        "recording": frame.get("recording_id"),
        "tab_id": frame.get("tab_id"),
        "url": frame.get("url"),
    }))
}

/// The `record.start` body: always a NEW tab (the extension used to attach to
/// "the active tab of the last-focused window", which is almost never the tab
/// the person meant — G-1), opened at `start_url` when one was given.
pub fn record_start_body(start_url: Option<String>) -> serde_json::Map<String, serde_json::Value> {
    let mut body = serde_json::Map::new();
    body.insert(jobs::payload::NEW_TAB.into(), serde_json::json!(true));
    if let Some(url) = start_url {
        body.insert(jobs::payload::START_URL.into(), serde_json::json!(url));
    }
    body
}

/// Only an explicit `started` from the extension means a tab is being recorded.
/// A `failed` (busy, `no_active_tab`, a debugger the page refused) or a reply
/// with no status is an error the person must see — the window used to treat
/// any reply as "recording", so a refused start left the button red with
/// nothing happening in Chrome.
pub fn record_start_outcome(status: Option<&str>, reason: Option<&str>) -> Result<(), IpcError> {
    crate::edge::observe(
        "record_start",
        &format!("{}:{}", status.unwrap_or("-"), reason.unwrap_or("-")),
    );
    match status {
        Some("started") => Ok(()),
        _ => Err(IpcError::InvalidRequest(format!(
            "record_failed:{}",
            reason.unwrap_or(status.unwrap_or("no_status"))
        ))),
    }
}

/// Validates the optional start URL, normalising blank to "no URL".
///
/// Pure so the rule is testable without a bridge: a recording starts in a tab,
/// and whether there is a URL to open first is the one decision here.
pub fn validate_start_url(raw: Option<&str>) -> Result<Option<String>, IpcError> {
    let Some(candidate) = raw.map(str::trim).filter(|value| !value.is_empty()) else {
        return Ok(None);
    };
    let url = url::Url::parse(candidate)
        .map_err(|_| IpcError::InvalidRequest("start_url_invalid".into()))?;
    if !matches!(url.scheme(), "https" | "http") {
        return Err(IpcError::InvalidRequest(format!(
            "start_url_scheme:{}",
            url.scheme()
        )));
    }
    Ok(Some(url.to_string()))
}

/// `record_stop` — stop recording and hand the steps back.
///
/// The steps come back in the canonical recorded-steps format
/// (`services/runtime/skill_types/_schemas.py`), so the caller can persist them
/// as a skill recording without a translation step.
#[tauri::command]
pub async fn record_stop(
    state: tauri::State<'_, HostState>,
) -> Result<serde_json::Value, IpcError> {
    let frame = state
        .device()
        .bridge()
        .request("record.stop", serde_json::Map::new())
        .await?;
    match jobs::read_extension_outcome(&frame.body) {
        jobs::ExtensionOutcome::Recorded { steps, notice } => {
            let count = steps.as_array().map_or(0, Vec::len);
            crate::edge::observe(
                "record_stop",
                &format!(
                    "success:steps={count}:notice={}",
                    notice.as_deref().unwrap_or("-")
                ),
            );
            let effect = crate::recording::reported_effect(&frame.body);
            Ok(crate::recording::record_stop_success(steps, notice, effect))
        }
        jobs::ExtensionOutcome::LoginRequired { system } => Ok(serde_json::json!({
            "status": "login_required",
            "notice": jobs::record_login_notice(system.as_deref()),
        })),
        jobs::ExtensionOutcome::Failed { reason } => {
            crate::edge::observe("record_stop", &format!("failed:{reason}"));
            Err(IpcError::InvalidRequest(format!("record_failed:{reason}")))
        }
        // A recording never waits for a code: the person is the one typing.
        jobs::ExtensionOutcome::ManualInputRequired { .. } => Err(IpcError::InvalidRequest(
            format!("record_failed:{}", jobs::MANUAL_INPUT_REQUIRED),
        )),
        // A recording that comes back with no steps is a failure, not an empty
        // success: persisting it would create a skill that does nothing.
        jobs::ExtensionOutcome::Done { .. } | jobs::ExtensionOutcome::Captured { .. } => {
            Err(IpcError::InvalidRequest("record_no_steps".into()))
        }
    }
}
