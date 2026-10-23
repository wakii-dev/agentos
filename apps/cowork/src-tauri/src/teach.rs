//! "Dạy việc" from Cowork — the same conversation backend the portal uses.
//!
//! No second teaching path: a session is created with
//! `POST /teach/from-requirement`, every turn goes to
//! `POST /teach/{session_id}/chat` and streams back the named SSE events
//! `delta · tool_call · draft_updated · ask_user · done · error`, a turn is
//! taken back with `POST /teach/{session_id}/chat/undo`, and sample files are
//! attached with `POST /uploads` bound to the session
//! (`services/api/routes_teams_chat.py`, `routes_teams.py`,
//! `routes_uploads.py` — read before this module was written).
//!
//! The host is here for the two things only it can do: it holds the bearer, so
//! it opens the stream; and it can read the machine's disk, so it turns a file
//! the user *chose* into a multipart part ([`crate::files`]). The frame grammar
//! stays in the webview — one parser, as with `chat.rs`.
//!
//! **The path prefix is one constant.** TB O-7 renamed this surface
//! `/teams/*` → `/teach/*`; [`TEACH_PREFIX`] was the single line that moved, and
//! [`chat_segments`] is how every call builds its path, so the rename could not
//! miss a call site.

use serde::{Deserialize, Serialize};

use crate::http::{HttpError, safe_id};
pub use crate::teach_schedule::{SCHEDULE_FREQS, TeachScheduleSpec};

/// Path prefix of the teaching surface. One constant: TB O-7 renamed
/// `/teams/*` → `/teach/*`, and this was the only line that moved.
pub const TEACH_PREFIX: &str = "teach";

/// Header naming the door a teach request came through (spec
/// teach-recorded-workflow-e2e R-1 / D-13, OpenAPI `AgentOSDoor`). The BFF stamps
/// `portal` on cookie requests; this host speaks for the other door. It is an
/// observation label on the session's events, never an authorization input.
pub const DOOR_HEADER: &str = "X-AgentOS-Door";

/// The door this host is.
pub const DOOR: &str = "cowork";

/// `extra` plus the door header — what EVERY `/teach/*` request this host makes
/// carries (and the writes bound to a session: its uploads, its test replays).
pub fn with_door(extra: &[(&'static str, String)]) -> Vec<(&'static str, String)> {
    let mut headers = extra.to_vec();
    headers.push((DOOR_HEADER, DOOR.to_string()));
    headers
}

/// `GET /{prefix}/{session_id}` — one session, what a door hydrates from.
pub fn session_segments(session_id: &str) -> Vec<String> {
    vec![TEACH_PREFIX.to_string(), session_id.to_string()]
}

/// `GET /{prefix}/{session_id}/events` — the session's live events (SSE).
pub fn events_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "events".to_string(),
    ]
}

/// Longest message one turn may carry — mirrors `ChatBody.message`
/// (`max_length=4000`), so an over-long turn is named here instead of coming
/// back as a 422 the user cannot read.
pub const MAX_MESSAGE_CHARS: usize = 4000;

/// Longest workflow name, so the teach card cannot push an unbounded string.
pub const MAX_NAME_CHARS: usize = 200;

/// `content_kind` values `POST /uploads` accepts.
pub const CONTENT_KINDS: &[&str] = &["table", "document"];

/// `POST /{prefix}/from-requirement` — create the session.
pub fn start_segments() -> Vec<String> {
    vec![TEACH_PREFIX.to_string(), "from-requirement".to_string()]
}

/// `POST /{prefix}/{session_id}/chat` — one turn.
pub fn chat_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "chat".to_string(),
    ]
}

/// `POST /{prefix}/{session_id}/chat/undo` — take back a turn.
pub fn undo_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "chat".to_string(),
        "undo".to_string(),
    ]
}

/// `POST /{prefix}/{session_id}/propose` — build the team from the analysis.
///
/// The ONE route that writes `team_proposal` / `skill_specs` / `current_graph`
/// (`services/api/routes_teams_propose.py`); without it an `analyzed` session has
/// only `analysis` and activation refuses it. Cowork calls this as a door, same
/// prefix as every other `/teach/*` command — no second team-building path.
pub fn propose_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "propose".to_string(),
    ]
}

/// The two sample slots a teach session accepts from Cowork (spec R-2):
/// `input` = dữ liệu đầu vào mẫu, `output` = dữ liệu đầu ra mẫu. Both are
/// `content_kind=table`; the slot is what tells them apart downstream.
pub const SAMPLE_SLOTS: &[&str] = &["input", "output"];

/// A resolved sample slot: the stable `slot_id` key (`intake:<slot>`) and the
/// `source_name`/`input_name` the sample-columns route persists under.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TeachSampleSlot {
    pub session_id: String,
    pub slot_id: String,
    pub input_name: String,
}

/// Validates a sample slot before it becomes a multipart field. Only the fixed
/// `input`/`output` slots are accepted — a free-text slot would let a caller key
/// a sample under anything and break the draft's two-slot model.
pub fn validate_sample_slot(session_id: &str, slot: &str) -> Result<TeachSampleSlot, HttpError> {
    let session_id = safe_id("session_id", session_id)?;
    let slot = slot.trim();
    if !SAMPLE_SLOTS.contains(&slot) {
        return Err(HttpError::InvalidInput(format!("sample_slot:{slot}")));
    }
    Ok(TeachSampleSlot {
        session_id,
        slot_id: format!("intake:{slot}"),
        input_name: slot.to_string(),
    })
}

/// `/{prefix}/{session_id}/intake/sample-columns` — the ONE sample path, shared
/// by POST (upload a sample → detect columns → persist under `sample_columns`,
/// so it shows in the draft's `uploaded_samples` and is deletable) and DELETE
/// (remove one file or a whole slot). On DELETE the `slot_id`/`filename` ride as
/// QUERY params, never path segments, because a `slot_id` like `intake:tên/nguồn`
/// contains `/` which the router rejects even percent-encoded (BE TD-0003).
pub fn sample_columns_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "intake".to_string(),
        "sample-columns".to_string(),
    ]
}

/// Back-compat alias used by the delete path; the segments are identical.
pub fn delete_sample_segments(session_id: &str) -> Vec<String> {
    sample_columns_segments(session_id)
}

/// What the host validated before posting a sample deletion.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TeachSampleDelete {
    pub session_id: String,
    pub slot_id: String,
    /// Empty ⇒ clear the entire slot (the route reads an omitted filename that way).
    pub filename: String,
}

/// Validates a sample deletion. `session_id` becomes a URL path segment (so it
/// gets the same `safe_id` guard as every other id); `slot_id` must be present
/// because it is the key the route deletes from. `filename` is optional (empty =
/// clear the slot) but, when present, is bounded so a hostile value cannot bloat
/// the query — it rides as a query param, never a path segment.
pub fn validate_delete_sample(
    session_id: &str,
    slot_id: &str,
    filename: Option<&str>,
) -> Result<TeachSampleDelete, HttpError> {
    let session_id = safe_id("session_id", session_id)?;
    let slot_id = slot_id.trim();
    if slot_id.is_empty() {
        return Err(HttpError::InvalidInput("slot_id_required".into()));
    }
    if slot_id.chars().count() > MAX_NAME_CHARS {
        return Err(HttpError::InvalidInput("slot_id_too_long".into()));
    }
    let filename = filename.unwrap_or_default().trim();
    if filename.chars().count() > MAX_NAME_CHARS {
        return Err(HttpError::InvalidInput("filename_too_long".into()));
    }
    Ok(TeachSampleDelete {
        session_id,
        slot_id: slot_id.to_string(),
        filename: filename.to_string(),
    })
}

/// What the host validated about a teach turn before building the request.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TeachTurn {
    pub session_id: String,
    pub message: String,
}

/// Validates a turn. Both fields become part of a request the host signs with
/// the user's bearer, and the session id becomes a URL path segment.
pub fn validate_turn(session_id: &str, message: &str) -> Result<TeachTurn, HttpError> {
    let session_id = safe_id("session_id", session_id)?;
    let message = message.trim();
    if message.is_empty() {
        return Err(HttpError::InvalidInput("message_empty".into()));
    }
    if message.chars().count() > MAX_MESSAGE_CHARS {
        return Err(HttpError::InvalidInput("message_too_long".into()));
    }
    Ok(TeachTurn {
        session_id,
        message: message.to_string(),
    })
}

/// Validates what `POST /{prefix}/from-requirement` needs.
///
/// The server requires a name (422 `REQUIRED_FIELD` otherwise) and at least one
/// of description/file on a fresh analyze; both gates are applied here so the
/// user sees the reason in the chat instead of a bare 422.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TeachStart {
    pub name: String,
    pub description: String,
    pub file_tokens: Vec<String>,
}

pub fn validate_start(
    name: &str,
    description: &str,
    file_tokens: &[String],
) -> Result<TeachStart, HttpError> {
    let name = name.trim();
    if name.is_empty() {
        return Err(HttpError::InvalidInput("name_required".into()));
    }
    if name.chars().count() > MAX_NAME_CHARS {
        return Err(HttpError::InvalidInput("name_too_long".into()));
    }
    let description = description.trim();
    if description.is_empty() && file_tokens.is_empty() {
        return Err(HttpError::InvalidInput("input_required".into()));
    }
    if description.chars().count() > MAX_MESSAGE_CHARS {
        return Err(HttpError::InvalidInput("description_too_long".into()));
    }
    Ok(TeachStart {
        name: name.to_string(),
        description: description.to_string(),
        file_tokens: file_tokens.to_vec(),
    })
}

/// Validates a `content_kind` before it becomes a form field.
pub fn validate_content_kind(value: Option<&str>) -> Result<String, HttpError> {
    match value {
        // `table` is what a sample spreadsheet is; it is the common case for
        // teaching a reconciliation, so it is the default rather than an error.
        None => Ok("table".to_string()),
        Some(kind) if CONTENT_KINDS.contains(&kind) => Ok(kind.to_string()),
        Some(kind) => Err(HttpError::InvalidInput(format!("content_kind:{kind}"))),
    }
}

/// `POST /teach/{session_id}/activate` — publish what was taught.
///
/// Built from the same [`TEACH_PREFIX`] as the conversation: after TB O-7 the
/// whole teaching surface is `/teach/*` and `POST /teams/{id}/activate` is
/// **gone**, so this is the ONE activation door — the only route that makes the
/// owning digital worker mandatory (ADR-0058, `services/api/routes_teach.py`).
/// There is no longer a second door that could publish a workflow with no owner.
pub fn activate_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "activate".to_string(),
    ]
}

/// `POST /teach/{id}/trial` — chạy thử (tùy chọn) trên dữ liệu mẫu. Cowork chỉ
/// dùng Mode A (`{"mode":"sample"}`): kiểm nhanh op-chain, KHÔNG bị publish-gate,
/// để người dùng xem trước kết quả trước khi kích hoạt (spec cowork-teach-trial-preview).
pub fn trial_segments(session_id: &str) -> Vec<String> {
    vec![
        TEACH_PREFIX.to_string(),
        session_id.to_string(),
        "trial".to_string(),
    ]
}

/// `schedule_mode` values the route accepts (`ActivateBody.schedule_mode`).
pub const SCHEDULE_MODES: &[&str] = &["auto", "manual"];

/// Longest `worker_id` the route accepts (`TeachActivateBody.worker_id`,
/// `max_length=64`).
pub const MAX_WORKER_ID_CHARS: usize = 64;

/// What the webview sends to activate. One payload rather than nine positional
/// arguments — it is also the shape the route takes, so the two read alike.
#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TeachActivateInput {
    pub session_id: String,
    pub worker_id: String,
    pub workflow_name: String,
    #[serde(default)]
    pub schedule: String,
    #[serde(default)]
    pub schedule_mode: Option<String>,
    #[serde(default)]
    pub department_scope: Option<Vec<String>>,
    #[serde(default)]
    pub notify_on: Option<Vec<String>>,
    #[serde(default)]
    pub supervisor: Option<String>,
    /// cowork-teach-activate-wizard R-5: structured schedule from the wizard,
    /// forwarded to the activate route's `schedule_spec`. Validated field-by-field
    /// before it leaves the host (allowlist freq/day) so a bad value is named here,
    /// not surfaced as a 422 the person cannot read.
    #[serde(default)]
    pub schedule_spec: Option<TeachScheduleSpec>,
}

/// What the host validated before posting an activation.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TeachActivation {
    pub session_id: String,
    pub worker_id: String,
    pub workflow_name: String,
    pub schedule: String,
    pub schedule_mode: String,
}

/// Validates an activation.
///
/// The owning digital worker is **required** — the route rejects a blank one
/// with a 422 whose pointer is `/worker_id`, and the point of checking here is
/// that the user reads "chọn nhân viên số" instead of a field error. The
/// schedule is required only in `auto` mode, exactly as the route has it.
pub fn validate_activation(
    session_id: &str,
    worker_id: &str,
    workflow_name: &str,
    schedule: &str,
    schedule_mode: Option<&str>,
) -> Result<TeachActivation, HttpError> {
    let session_id = safe_id("session_id", session_id)?;
    let worker_id = worker_id.trim();
    if worker_id.is_empty() {
        return Err(HttpError::InvalidInput("worker_id_required".into()));
    }
    if worker_id.chars().count() > MAX_WORKER_ID_CHARS {
        return Err(HttpError::InvalidInput("worker_id_too_long".into()));
    }
    // It becomes a lookup key, not a path segment, but the same character rule
    // keeps a hostile value out of the request body.
    let worker_id = safe_id("worker_id", worker_id)?;
    let workflow_name = workflow_name.trim();
    if workflow_name.is_empty() {
        return Err(HttpError::InvalidInput("workflow_name_required".into()));
    }
    if workflow_name.chars().count() > MAX_NAME_CHARS {
        return Err(HttpError::InvalidInput("workflow_name_too_long".into()));
    }
    let schedule_mode = match schedule_mode {
        None => "auto",
        Some(mode) if SCHEDULE_MODES.contains(&mode) => mode,
        Some(mode) => return Err(HttpError::InvalidInput(format!("schedule_mode:{mode}"))),
    };
    let schedule = schedule.trim();
    if schedule_mode == "auto" && schedule.is_empty() {
        return Err(HttpError::InvalidInput("schedule_required".into()));
    }
    Ok(TeachActivation {
        session_id,
        worker_id,
        workflow_name: workflow_name.to_string(),
        schedule: schedule.to_string(),
        schedule_mode: schedule_mode.to_string(),
    })
}

/// One digital worker, as the owner picker needs it.
///
/// A projection of the `Worker` schema (`workers/roster_shape.py::to_contract`),
/// not a second definition: only the fields the picker shows are carried, so a
/// field added server-side does not have to be mirrored here.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct TeachWorker {
    pub worker_id: String,
    pub display_name: String,
    /// Job role name, empty when the worker has none.
    pub job_role: String,
    pub status: String,
}

impl TeachWorker {
    /// Reads `{items:[…]}` from `GET /workers`. Items without an id are skipped
    /// rather than rendered as a pickable blank.
    pub fn list_from_response(value: &serde_json::Value) -> Vec<Self> {
        value
            .get("items")
            .and_then(|v| v.as_array())
            .map(|items| items.iter().filter_map(Self::one).collect())
            .unwrap_or_default()
    }

    fn one(item: &serde_json::Value) -> Option<Self> {
        let worker_id = item.get("worker_id").and_then(|v| v.as_str())?;
        if worker_id.is_empty() {
            return None;
        }
        Some(Self {
            worker_id: worker_id.to_string(),
            display_name: item
                .get("display_name")
                .and_then(|v| v.as_str())
                .unwrap_or_default()
                .to_string(),
            job_role: item
                .get("job_role")
                .and_then(|r| r.get("name"))
                .and_then(|v| v.as_str())
                .unwrap_or_default()
                .to_string(),
            status: item
                .get("status")
                .and_then(|v| v.as_str())
                .unwrap_or("active")
                .to_string(),
        })
    }
}

/// The session as the webview needs it after creation.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct TeachSession {
    pub session_id: String,
    pub name: String,
    pub analyze_status: String,
}

impl TeachSession {
    /// Reads `{"ok":true,"data":{session_id,name,analyze_status,…}}`.
    ///
    /// A response without a session id is a failure, not an empty session: the
    /// next turn would otherwise POST to `/teach//chat`.
    pub fn from_response(value: &serde_json::Value) -> Result<Self, HttpError> {
        let data = value.get("data").unwrap_or(value);
        let text = |key: &str| data.get(key).and_then(|v| v.as_str()).unwrap_or_default();
        let session_id = safe_id("session_id", text("session_id"))?;
        Ok(Self {
            session_id,
            name: text("name").to_string(),
            analyze_status: match text("analyze_status") {
                "" => "analyzing".to_string(),
                status => status.to_string(),
            },
        })
    }
}

/// One attached file, as reported back to the webview after the upload.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct TeachAttachment {
    pub name: String,
    pub bytes: u64,
    /// `true` when the core stored it in object storage (so a worker pod can
    /// read it), `false` when it fell back to the API pod's filesystem.
    pub durable: bool,
}

impl TeachAttachment {
    /// Reads the `POST /uploads` answer. `key` present ⇒ object storage.
    pub fn from_response(name: &str, bytes: u64, value: &serde_json::Value) -> Self {
        let durable = value
            .get("key")
            .and_then(|v| v.as_str())
            .is_some_and(|key| !key.is_empty());
        Self {
            name: name.to_string(),
            bytes,
            durable,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_teach_request_names_this_door() {
        let core = crate::http::CoreClient::new(
            crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap(),
        )
        .unwrap();
        let segments = events_segments("ts_1");
        let segs: Vec<&str> = segments.iter().map(String::as_str).collect();
        let extra = [("Last-Event-ID", "7".to_string())];
        for request in [
            core.request(reqwest::Method::GET, &segs, "tok", &with_door(&[]))
                .unwrap(),
            core.stream_request(reqwest::Method::GET, &segs, "tok", &with_door(&extra))
                .unwrap(),
        ] {
            let built = request.build().unwrap();
            assert_eq!(built.headers()[DOOR_HEADER], "cowork");
            assert_eq!(built.url().path(), "/api/teach/ts_1/events");
        }
        assert_eq!(
            with_door(&extra),
            vec![
                ("Last-Event-ID", "7".to_string()),
                (DOOR_HEADER, "cowork".to_string())
            ]
        );
        assert_eq!(session_segments("ts_1"), vec!["teach", "ts_1"]);
    }

    #[test]
    fn every_path_is_built_from_the_one_prefix() {
        // RED when a call site hardcodes "teams": TB O-7 renamed this surface to
        // /teach/* with NO alias, and a missed literal would 404 at run time only.
        assert_eq!(start_segments(), ["teach", "from-requirement"]);
        assert_eq!(chat_segments("sess_1"), ["teach", "sess_1", "chat"]);
        assert_eq!(undo_segments("sess_1"), ["teach", "sess_1", "chat", "undo"]);
        assert_eq!(propose_segments("sess_1"), ["teach", "sess_1", "propose"]);
        for segments in [
            start_segments(),
            chat_segments("s"),
            undo_segments("s"),
            propose_segments("s"),
        ] {
            assert_eq!(segments[0], TEACH_PREFIX);
        }
    }

    #[test]
    fn activation_goes_to_the_one_owner_mandatory_door() {
        // RED when someone reintroduces a second activation path: TB O-7 retired
        // `POST /teams/{id}/activate`, which published a workflow with NO owning
        // digital worker — the whole thing routes_teach.py exists to prevent
        // (ADR-0058). Activation must share the one teach prefix.
        assert_eq!(activate_segments("sess_1"), ["teach", "sess_1", "activate"]);
        assert_eq!(activate_segments("s")[0], TEACH_PREFIX);
        // Chạy thử (tùy chọn) dùng chung prefix /teach — không mở đường thứ hai.
        assert_eq!(trial_segments("sess_1"), ["teach", "sess_1", "trial"]);
        assert_eq!(trial_segments("s")[0], TEACH_PREFIX);
    }

    #[test]
    fn an_activation_without_an_owner_is_refused_before_the_request() {
        let ok = validate_activation(
            "sess_8f21ac9b",
            "wrk_221b",
            "  Đối soát sổ phụ MB  ",
            " 0 8 * * * ",
            Some("auto"),
        )
        .unwrap();
        assert_eq!(ok.worker_id, "wrk_221b");
        assert_eq!(ok.workflow_name, "Đối soát sổ phụ MB");
        assert_eq!(ok.schedule, "0 8 * * *");
        assert_eq!(ok.schedule_mode, "auto");

        for (worker, why) in [("", "blank"), ("   ", "whitespace")] {
            assert_eq!(
                validate_activation("sess_1", worker, "Tên", "0 8 * * *", None)
                    .unwrap_err()
                    .to_string(),
                "invalid_input:worker_id_required",
                "{why}"
            );
        }
        assert_eq!(
            validate_activation(
                "sess_1",
                &"w".repeat(MAX_WORKER_ID_CHARS + 1),
                "T",
                "s",
                None
            )
            .unwrap_err()
            .to_string(),
            "invalid_input:worker_id_too_long"
        );
        // A hostile worker id must not reach the body.
        assert_eq!(
            validate_activation("sess_1", "../../admin", "T", "s", None)
                .unwrap_err()
                .code(),
            "invalid_input"
        );
    }

    #[test]
    fn a_schedule_is_required_only_in_auto_mode() {
        // Mirrors routes_teams_activate.py: manual runs on demand.
        assert_eq!(
            validate_activation("sess_1", "wrk_1", "Tên", "", Some("auto"))
                .unwrap_err()
                .to_string(),
            "invalid_input:schedule_required"
        );
        let manual =
            validate_activation("sess_1", "wrk_1", "Tên", "", Some("manual")).expect("manual");
        assert_eq!(manual.schedule, "");
        assert_eq!(manual.schedule_mode, "manual");
        // Default is auto, so an omitted mode still demands a schedule.
        assert_eq!(
            validate_activation("sess_1", "wrk_1", "Tên", "", None)
                .unwrap_err()
                .code(),
            "invalid_input"
        );
        assert_eq!(
            validate_activation("sess_1", "wrk_1", "Tên", "s", Some("whenever"))
                .unwrap_err()
                .to_string(),
            "invalid_input:schedule_mode:whenever"
        );
        assert_eq!(
            validate_activation("sess_1", "wrk_1", "  ", "s", None)
                .unwrap_err()
                .to_string(),
            "invalid_input:workflow_name_required"
        );
    }

    #[test]
    fn the_owner_picker_reads_the_worker_page_and_skips_unusable_rows() {
        let page = serde_json::json!({
            "items": [
                { "worker_id": "wrk_221b", "display_name": "Kế toán Thuế",
                  "job_role": { "id": "jr_1", "name": "Chuyên viên thuế" },
                  "status": "active", "visibility": "department" },
                // No id ⇒ not pickable; rendering it would post an empty owner.
                { "display_name": "Chưa đặt tên" },
                { "worker_id": "", "display_name": "Trống" },
                { "worker_id": "wrk_90af", "display_name": "Thủ quỹ" },
            ],
            "has_more": false
        });
        let workers = TeachWorker::list_from_response(&page);
        assert_eq!(workers.len(), 2);
        assert_eq!(workers[0].worker_id, "wrk_221b");
        assert_eq!(workers[0].job_role, "Chuyên viên thuế");
        assert_eq!(workers[0].status, "active");
        // Missing optional fields default rather than failing the whole page.
        assert_eq!(workers[1].job_role, "");
        assert_eq!(workers[1].status, "active");
        assert!(TeachWorker::list_from_response(&serde_json::json!({})).is_empty());
    }

    #[test]
    fn a_turn_is_trimmed_and_bounded() {
        let turn = validate_turn("sess_8f21ac9b", "  mỗi sáng đối soát sổ phụ MB  ").unwrap();
        assert_eq!(turn.session_id, "sess_8f21ac9b");
        assert_eq!(turn.message, "mỗi sáng đối soát sổ phụ MB");

        assert_eq!(
            validate_turn("sess_1", "   ").unwrap_err().to_string(),
            "invalid_input:message_empty"
        );
        // The cap counts CHARACTERS, not bytes: a Vietnamese message is
        // multi-byte, and a byte cap would reject a message the server accepts.
        let long = "ố".repeat(MAX_MESSAGE_CHARS);
        assert!(validate_turn("sess_1", &long).is_ok());
        assert_eq!(
            validate_turn("sess_1", &"ố".repeat(MAX_MESSAGE_CHARS + 1))
                .unwrap_err()
                .code(),
            "invalid_input"
        );
    }

    #[test]
    fn a_hostile_session_id_cannot_reach_the_url_builder() {
        for hostile in ["../../admin", "sess 1", "sess/../x", ""] {
            assert_eq!(
                validate_turn(hostile, "hi").unwrap_err().code(),
                "invalid_input",
                "{hostile}"
            );
        }
    }

    #[test]
    fn starting_a_session_needs_a_name_and_some_input() {
        let start = validate_start("Đối soát sổ phụ MB", "mỗi sáng 8h", &[]).unwrap();
        assert_eq!(start.name, "Đối soát sổ phụ MB");
        assert_eq!(start.description, "mỗi sáng 8h");

        assert_eq!(
            validate_start("  ", "mô tả", &[]).unwrap_err().to_string(),
            "invalid_input:name_required"
        );
        // Neither text nor a file ⇒ the server's OR-gate would 422; say so here.
        assert_eq!(
            validate_start("Tên", "", &[]).unwrap_err().to_string(),
            "invalid_input:input_required"
        );
        // A file alone is enough.
        assert!(validate_start("Tên", "", &["tok_1".to_string()]).is_ok());
        assert_eq!(
            validate_start(&"x".repeat(MAX_NAME_CHARS + 1), "mô tả", &[])
                .unwrap_err()
                .to_string(),
            "invalid_input:name_too_long"
        );
    }

    #[test]
    fn content_kind_is_restricted_to_what_the_route_accepts() {
        assert_eq!(validate_content_kind(None).unwrap(), "table");
        assert_eq!(validate_content_kind(Some("document")).unwrap(), "document");
        assert_eq!(
            validate_content_kind(Some("'; DROP TABLE uploads"))
                .unwrap_err()
                .code(),
            "invalid_input"
        );
    }

    #[test]
    fn a_sample_slot_is_restricted_to_input_or_output() {
        let input = validate_sample_slot("sess_1", "  input  ").unwrap();
        assert_eq!(input.slot_id, "intake:input");
        assert_eq!(input.input_name, "input");
        let output = validate_sample_slot("sess_1", "output").unwrap();
        assert_eq!(output.slot_id, "intake:output");
        // A free-text slot is refused — the draft's two-slot model must hold.
        for bad in ["", "document", "intake:input", "../x"] {
            assert_eq!(
                validate_sample_slot("sess_1", bad).unwrap_err().code(),
                "invalid_input",
                "{bad}"
            );
        }
        // The upload path and the delete path share ONE segment builder.
        assert_eq!(
            sample_columns_segments("sess_1"),
            delete_sample_segments("sess_1")
        );
        assert_eq!(
            sample_columns_segments("sess_1"),
            ["teach", "sess_1", "intake", "sample-columns"]
        );
    }

    #[test]
    fn the_delete_sample_path_is_built_from_the_one_prefix() {
        // RED when a call site hardcodes "teams" or drops the intake tail: the BE
        // route is /teach/{id}/intake/sample-columns and slot_id/filename ride as
        // QUERY params (TD-0003), never as these path segments.
        assert_eq!(
            delete_sample_segments("sess_1"),
            ["teach", "sess_1", "intake", "sample-columns"]
        );
        assert_eq!(delete_sample_segments("s")[0], TEACH_PREFIX);
    }

    #[test]
    fn a_sample_deletion_is_validated_before_the_request() {
        // A whole-slot clear: no filename.
        let clear = validate_delete_sample("sess_8f21ac9b", "  intake:CQT  ", None).unwrap();
        assert_eq!(clear.session_id, "sess_8f21ac9b");
        assert_eq!(clear.slot_id, "intake:CQT");
        assert_eq!(clear.filename, "");

        // One file inside a slot.
        let one = validate_delete_sample("sess_1", "intake:CQT", Some("  sao-ke.xlsx  ")).unwrap();
        assert_eq!(one.filename, "sao-ke.xlsx");

        // slot_id is required (it is the key the route deletes from).
        for (slot, why) in [("", "empty"), ("   ", "whitespace")] {
            assert_eq!(
                validate_delete_sample("sess_1", slot, None)
                    .unwrap_err()
                    .to_string(),
                "invalid_input:slot_id_required",
                "{why}"
            );
        }
        assert_eq!(
            validate_delete_sample("sess_1", &"x".repeat(MAX_NAME_CHARS + 1), None)
                .unwrap_err()
                .to_string(),
            "invalid_input:slot_id_too_long"
        );
        assert_eq!(
            validate_delete_sample(
                "sess_1",
                "intake:CQT",
                Some(&"f".repeat(MAX_NAME_CHARS + 1))
            )
            .unwrap_err()
            .to_string(),
            "invalid_input:filename_too_long"
        );
        // A hostile session id cannot reach the URL builder.
        for hostile in ["../../admin", "sess 1", "sess/../x", ""] {
            assert_eq!(
                validate_delete_sample(hostile, "intake:CQT", None)
                    .unwrap_err()
                    .code(),
                "invalid_input",
                "{hostile}"
            );
        }
    }

    #[test]
    fn the_session_is_read_from_the_envelope_the_route_returns() {
        let body = serde_json::json!({
            "ok": true,
            "data": { "session_id": "sess_8f21ac9b", "name": "Đối soát", "analyze_status": "analyzing" }
        });
        let session = TeachSession::from_response(&body).unwrap();
        assert_eq!(session.session_id, "sess_8f21ac9b");
        assert_eq!(session.name, "Đối soát");
        assert_eq!(session.analyze_status, "analyzing");
        assert_eq!(
            serde_json::to_string(&session).unwrap(),
            r#"{"session_id":"sess_8f21ac9b","name":"Đối soát","analyze_status":"analyzing"}"#
        );
    }

    #[test]
    fn a_response_without_a_session_id_fails_instead_of_posting_to_an_empty_path() {
        for body in [
            serde_json::json!({ "ok": true, "data": {} }),
            serde_json::json!({ "ok": true }),
            serde_json::json!({ "data": { "session_id": "../admin" } }),
        ] {
            assert_eq!(
                TeachSession::from_response(&body).unwrap_err().code(),
                "invalid_input"
            );
        }
    }

    #[test]
    fn an_attachment_reports_whether_a_worker_pod_will_be_able_to_read_it() {
        // The distinction matters: a local-FS path works in dev and dooms a run
        // on the cluster, so the UI must be able to say so.
        let durable = TeachAttachment::from_response(
            "sao-ke.xlsx",
            11,
            &serde_json::json!({ "key": "uploads/sao-ke.xlsx", "path": null }),
        );
        assert!(durable.durable);
        let local = TeachAttachment::from_response(
            "sao-ke.xlsx",
            11,
            &serde_json::json!({ "path": "/tmp/sao-ke.xlsx" }),
        );
        assert!(!local.durable);
        assert_eq!(local.name, "sao-ke.xlsx");
        assert_eq!(local.bytes, 11);
    }
}
