//! Links in and out of the app: a recording request from Dạy việc, and a Portal
//! page opened in the system browser.
//!
//! **In — `rai-cowork://record?…` (spec `tax-reconciliation-onboarding` R-4).**
//! The Portal's teach step asks this machine to record one step:
//!
//! ```text
//! rai-cowork://record?teach_session_id=<id>&step_key=<key>[&start_url=<enc>][&label=<enc>]
//! ```
//!
//! A deep link is attacker-supplied input (any web page can navigate to one),
//! so [`parse_record_request`] is strict: only the `record` host, only those four
//! parameters, each at most once; ids are opaque `[A-Za-z0-9_-]{1,128}`;
//! `start_url` is http(s) with no credentials in it; `label` is plain text. A
//! valid request is kept in [`PendingRecord`] (the window may not be mounted yet
//! on a cold start), pushed to the main window as [`RECORD_REQUEST_EVENT`], and
//! the window is brought forward. **Nothing is recorded until the person presses
//! "Bắt đầu ghi"** — the link only fills the card in.
//!
//! **In — `rai-cowork://teach?id=<session_id>` (spec teach-recorded-workflow-e2e
//! R-1, D-13).** The Portal's "Mở trên Cowork" opens the SAME teach session in
//! this window. Same strictness: only the `teach` host, only `id`, once, opaque.
//! A valid id is kept in [`PendingTeach`] for a cold start and pushed as
//! [`TEACH_OPEN_EVENT`]; a refused one is pushed as `{error: <rule>}`.
//!
//! **Out — [`portal_open`].** A chat card may point at a Portal page (the teach
//! session a `teach` turn opened, `/runs`, a workflow). The webview holds no
//! opener permission, so it asks the host, which accepts only a same-site PATH
//! made of opaque segments and joins it to the core's own origin. The webview
//! can therefore never make the host open an arbitrary URL.

use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_opener::OpenerExt as _;
use url::Url;

use crate::ipc::IpcError;
use crate::{HostState, MAIN_WINDOW};

/// Host → main window: a recording request arrived (or was refused).
pub const RECORD_REQUEST_EVENT: &str = "cowork://record-request";

/// Host → main window: open a teach session (`{session_id}` or `{error}`).
pub const TEACH_OPEN_EVENT: &str = "cowork://teach-open";

/// The deep-link scheme (`tauri.conf.json` → `plugins.deep-link`).
const SCHEME: &str = "rai-cowork";
/// `rai-cowork://record?…` parses with "record" as the HOST, not the path.
const RECORD_HOST: &str = "record";
/// `rai-cowork://teach?id=…` — open one teach session.
const TEACH_HOST: &str = "teach";
/// Longest opaque id accepted (matches the route's `1..128`).
const MAX_ID_LEN: usize = 128;
/// Longest start address accepted (matches the route's `target_url ≤ 2048`).
const MAX_URL_LEN: usize = 2048;
/// Longest step label accepted, in characters.
const MAX_LABEL_CHARS: usize = 200;
/// Longest Portal path the host will open, and its deepest nesting.
const MAX_PORTAL_PATH_LEN: usize = 512;
const MAX_PORTAL_SEGMENTS: usize = 8;

/// One recording request from a teach step.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct RecordRequest {
    pub teach_session_id: String,
    pub step_key: String,
    pub start_url: Option<String>,
    pub label: Option<String>,
}

/// The teach step a recording is saved for — what `record_save` forwards as
/// `teach_session_id` + `step_key` (`POST /devices/recordings`).
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TeachStepRef {
    pub teach_session_id: String,
    pub step_key: String,
}

impl TeachStepRef {
    /// Both halves must be opaque ids; the webview is not trusted to have checked.
    pub fn validated(self) -> Result<Self, IpcError> {
        if !is_opaque_id(&self.teach_session_id) {
            return Err(IpcError::InvalidRequest("teach_session_id_invalid".into()));
        }
        if !is_opaque_id(&self.step_key) {
            return Err(IpcError::InvalidRequest("step_key_invalid".into()));
        }
        Ok(self)
    }
}

/// Why a link was not taken by one parser (record or teach).
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum LinkError {
    /// Some other `rai-cowork://` link (e.g. `pair`, or the other parser's
    /// host): not this parser's to handle. Name kept from the record parser.
    #[error("not_a_record_link")]
    NotRecord,
    /// A link of this parser's host that breaks the contract; the code names the rule.
    #[error("record_link_invalid:{0}")]
    Invalid(&'static str),
}

/// `[A-Za-z0-9_-]{1,128}` — the shape of every id a deep link may carry.
pub fn is_opaque_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= MAX_ID_LEN
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
}

/// Parses and validates a `rai-cowork://record?…` link.
pub fn parse_record_request(raw: &str) -> Result<RecordRequest, LinkError> {
    let url = Url::parse(raw).map_err(|_| LinkError::Invalid("url"))?;
    if url.scheme() != SCHEME || url.host_str() != Some(RECORD_HOST) {
        return Err(LinkError::NotRecord);
    }
    if !matches!(url.path(), "" | "/")
        || url.port().is_some()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.fragment().is_some()
    {
        return Err(LinkError::Invalid("shape"));
    }
    let (mut session, mut step, mut start, mut label) = (None, None, None, None);
    for (key, value) in url.query_pairs() {
        let slot = match key.as_ref() {
            "teach_session_id" => &mut session,
            "step_key" => &mut step,
            "start_url" => &mut start,
            "label" => &mut label,
            _ => return Err(LinkError::Invalid("unknown_param")),
        };
        if slot.replace(value.into_owned()).is_some() {
            return Err(LinkError::Invalid("duplicate_param"));
        }
    }
    let teach_session_id = session
        .filter(|v| is_opaque_id(v))
        .ok_or(LinkError::Invalid("teach_session_id"))?;
    let step_key = step
        .filter(|v| is_opaque_id(v))
        .ok_or(LinkError::Invalid("step_key"))?;
    Ok(RecordRequest {
        teach_session_id,
        step_key,
        start_url: read_start_url(start)?,
        label: read_label(label)?,
    })
}

/// http(s) only, with a host, and no `user:pass@` (a password must never ride a
/// link that ends up in the extension and in `target_url`).
fn read_start_url(raw: Option<String>) -> Result<Option<String>, LinkError> {
    let Some(candidate) = raw.map(|v| v.trim().to_string()).filter(|v| !v.is_empty()) else {
        return Ok(None);
    };
    if candidate.len() > MAX_URL_LEN {
        return Err(LinkError::Invalid("start_url_too_long"));
    }
    let url = Url::parse(&candidate).map_err(|_| LinkError::Invalid("start_url"))?;
    if !matches!(url.scheme(), "https" | "http") || url.host_str().is_none() {
        return Err(LinkError::Invalid("start_url_scheme"));
    }
    if !url.username().is_empty() || url.password().is_some() {
        return Err(LinkError::Invalid("start_url_credentials"));
    }
    Ok(Some(url.to_string()))
}

/// Plain text: no control characters, bounded, blank ⇒ none.
fn read_label(raw: Option<String>) -> Result<Option<String>, LinkError> {
    let Some(label) = raw.map(|v| v.trim().to_string()).filter(|v| !v.is_empty()) else {
        return Ok(None);
    };
    if label.chars().count() > MAX_LABEL_CHARS {
        return Err(LinkError::Invalid("label_too_long"));
    }
    if label.chars().any(char::is_control) {
        return Err(LinkError::Invalid("label_control"));
    }
    Ok(Some(label))
}

/// A `rai-cowork://teach?id=…` link, validated: the session to open.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct TeachOpen {
    pub session_id: String,
}

/// Parses and validates a `rai-cowork://teach?id=…` link ([`LinkError::NotRecord`]
/// for a link that is not a teach link — it is someone else's to handle).
pub fn parse_teach_open(raw: &str) -> Result<TeachOpen, LinkError> {
    let url = Url::parse(raw).map_err(|_| LinkError::Invalid("url"))?;
    if url.scheme() != SCHEME || url.host_str() != Some(TEACH_HOST) {
        return Err(LinkError::NotRecord);
    }
    if !matches!(url.path(), "" | "/")
        || url.port().is_some()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.fragment().is_some()
    {
        return Err(LinkError::Invalid("shape"));
    }
    let mut id = None;
    for (key, value) in url.query_pairs() {
        if key != "id" {
            return Err(LinkError::Invalid("unknown_param"));
        }
        if id.replace(value.into_owned()).is_some() {
            return Err(LinkError::Invalid("duplicate_param"));
        }
    }
    let session_id = id
        .filter(|v| is_opaque_id(v))
        .ok_or(LinkError::Invalid("id"))?;
    Ok(TeachOpen { session_id })
}

/// The teach session a link asked for before the window listened. Latest wins.
#[derive(Debug, Default)]
pub struct PendingTeach(Mutex<Option<TeachOpen>>);

impl PendingTeach {
    pub fn offer(&self, open: TeachOpen) {
        *self.0.lock().expect("pending teach poisoned") = Some(open);
    }

    pub fn take(&self) -> Option<TeachOpen> {
        self.0.lock().expect("pending teach poisoned").take()
    }
}

/// The request waiting for the window, if any. The latest link wins.
#[derive(Debug, Default)]
pub struct PendingRecord(Mutex<Option<RecordRequest>>);

impl PendingRecord {
    pub fn offer(&self, request: RecordRequest) {
        *self.0.lock().expect("pending record poisoned") = Some(request);
    }

    pub fn take(&self) -> Option<RecordRequest> {
        self.0.lock().expect("pending record poisoned").take()
    }
}

/// What the window is told about one link. `None` for links that are not ours.
pub fn record_event(raw: &str) -> Option<Result<RecordRequest, &'static str>> {
    match parse_record_request(raw) {
        Ok(request) => Some(Ok(request)),
        Err(LinkError::NotRecord) => None,
        Err(LinkError::Invalid(code)) => Some(Err(code)),
    }
}

/// Handles the URLs the deep-link plugin delivered.
///
/// A refused link is reported to the window by its rule code and logged by
/// code only — the link itself (which may carry anything) is never logged.
pub fn handle_urls(app: &tauri::AppHandle, urls: &[Url]) {
    for url in urls {
        match record_event(url.as_str()) {
            None => {}
            Some(Ok(request)) => {
                app.state::<PendingRecord>().offer(request.clone());
                let _ = app.emit_to(MAIN_WINDOW, RECORD_REQUEST_EVENT, &request);
                bring_forward(app);
            }
            Some(Err(code)) => refuse(app, RECORD_REQUEST_EVENT, "record_link_refused", code),
        }
        match parse_teach_open(url.as_str()) {
            Err(LinkError::NotRecord) => {}
            Ok(open) => {
                app.state::<PendingTeach>().offer(open.clone());
                let _ = app.emit_to(MAIN_WINDOW, TEACH_OPEN_EVENT, &open);
                bring_forward(app);
            }
            Err(LinkError::Invalid(code)) => {
                refuse(app, TEACH_OPEN_EVENT, "teach_link_refused", code)
            }
        }
    }
}

fn refuse(app: &tauri::AppHandle, event: &str, metric: &str, code: &'static str) {
    crate::edge::observe(metric, code);
    let _ = app.emit_to(MAIN_WINDOW, event, serde_json::json!({ "error": code }));
    bring_forward(app);
}

/// Wires the deep-link plugin: a link that arrives while running, and the one
/// that launched the app (cold start).
pub fn install(app: &tauri::App) {
    use tauri_plugin_deep_link::DeepLinkExt as _;
    let links = app.handle().clone();
    app.deep_link().on_open_url(move |event| {
        handle_urls(&links, &event.urls());
    });
    if let Ok(Some(urls)) = app.deep_link().get_current() {
        handle_urls(app.handle(), &urls);
    }
}

fn bring_forward(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW) {
        // A phone has no minimised window (Tauri: desktop-only API).
        #[cfg(desktop)]
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// `record_request_take` — the request a link left before the window listened.
#[tauri::command]
pub fn record_request_take(pending: tauri::State<'_, PendingRecord>) -> Option<RecordRequest> {
    pending.take()
}

/// `teach_open_take` — the teach session a link left before the window listened.
#[tauri::command]
pub fn teach_open_take(pending: tauri::State<'_, PendingTeach>) -> Option<TeachOpen> {
    pending.take()
}

/// Joins a Portal PATH to the core's origin.
///
/// Only `/seg/seg…` with opaque segments: no query, no fragment, no `..`, no
/// `//host`. The origin is the core's (the Portal is served from the same
/// ingress), never one the caller names.
pub fn portal_url(core_base: &str, path: &str) -> Result<Url, IpcError> {
    let invalid = |rule: &str| IpcError::InvalidRequest(format!("portal_path_{rule}"));
    if path.len() > MAX_PORTAL_PATH_LEN || !path.starts_with('/') {
        return Err(invalid("shape"));
    }
    let segments: Vec<&str> = path[1..].split('/').collect();
    if segments.len() > MAX_PORTAL_SEGMENTS || !segments.iter().all(|s| is_opaque_id(s)) {
        return Err(invalid("segment"));
    }
    let mut url = Url::parse(core_base).map_err(|_| invalid("base"))?;
    url.set_path(path);
    url.set_query(None);
    url.set_fragment(None);
    Ok(url)
}

/// `portal_open` — open a Portal page in the system browser.
#[tauri::command]
pub fn portal_open(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    path: String,
) -> Result<(), IpcError> {
    let url = portal_url(state.core().config().base_url(), path.trim())?;
    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|e| IpcError::Host(format!("portal_open:{e}")))
}

#[cfg(test)]
mod tests {
    use super::*;

    const GOOD: &str = "rai-cowork://record?teach_session_id=ts_7f3a&step_key=tai_mst_1";

    #[test]
    fn a_record_link_yields_the_step_and_nothing_else() {
        let request = parse_record_request(&format!(
            "{GOOD}&start_url=https%3A%2F%2Fthuedientu.gdt.gov.vn%2Ftra-cuu&label=T%E1%BA%A3i%20t%E1%BB%9D%20khai"
        ))
        .expect("valid link");
        assert_eq!(
            request,
            RecordRequest {
                teach_session_id: "ts_7f3a".into(),
                step_key: "tai_mst_1".into(),
                start_url: Some("https://thuedientu.gdt.gov.vn/tra-cuu".into()),
                label: Some("Tải tờ khai".into()),
            }
        );
        let bare = parse_record_request(GOOD).expect("start_url and label are optional");
        assert_eq!((bare.start_url, bare.label), (None, None));
    }

    #[test]
    fn bad_ids_are_refused() {
        for (link, rule) in [
            ("rai-cowork://record?step_key=s1", "teach_session_id"),
            ("rai-cowork://record?teach_session_id=ts_1", "step_key"),
            (
                "rai-cowork://record?teach_session_id=&step_key=s1",
                "teach_session_id",
            ),
            (
                "rai-cowork://record?teach_session_id=ts%2F..&step_key=s1",
                "teach_session_id",
            ),
            (
                "rai-cowork://record?teach_session_id=ts_1&step_key=a%20b",
                "step_key",
            ),
            (
                "rai-cowork://record?teach_session_id=ts.1&step_key=s1",
                "teach_session_id",
            ),
        ] {
            assert_eq!(
                parse_record_request(link),
                Err(LinkError::Invalid(rule)),
                "{link}"
            );
        }
        let long = "a".repeat(MAX_ID_LEN + 1);
        assert!(
            parse_record_request(&format!(
                "rai-cowork://record?teach_session_id={long}&step_key=s"
            ))
            .is_err()
        );
    }

    #[test]
    fn a_start_url_must_be_http_without_credentials() {
        for (start, rule) in [
            ("javascript%3Aalert(1)", "start_url_scheme"),
            ("file%3A%2F%2F%2Fetc%2Fpasswd", "start_url_scheme"),
            ("chrome%3A%2F%2Fsettings", "start_url_scheme"),
            (
                "https%3A%2F%2Fuser%3Apw%40portal.vn%2F",
                "start_url_credentials",
            ),
            ("not%20a%20url", "start_url"),
        ] {
            assert_eq!(
                parse_record_request(&format!("{GOOD}&start_url={start}")),
                Err(LinkError::Invalid(rule)),
                "{start}"
            );
        }
    }

    #[test]
    fn the_link_shape_is_strict() {
        for (link, rule) in [
            (format!("{GOOD}&step_key=again"), "duplicate_param"),
            (format!("{GOOD}&auto_start=1"), "unknown_param"),
            (format!("{GOOD}&label=a%0Ab"), "label_control"),
            (
                "rai-cowork://record/x?teach_session_id=t&step_key=s".to_string(),
                "shape",
            ),
            (format!("{GOOD}#frag"), "shape"),
        ] {
            assert_eq!(
                parse_record_request(&link),
                Err(LinkError::Invalid(rule)),
                "{link}"
            );
        }
        // Not ours: other hosts and schemes are left alone, not reported.
        assert_eq!(
            parse_record_request("rai-cowork://pair?code=ABC"),
            Err(LinkError::NotRecord)
        );
        assert_eq!(
            parse_record_request("https://record?teach_session_id=t&step_key=s"),
            Err(LinkError::NotRecord)
        );
        assert!(record_event("rai-cowork://pair?code=ABC").is_none());
        assert_eq!(
            record_event("rai-cowork://record?step_key=s"),
            Some(Err("teach_session_id"))
        );
    }

    #[test]
    fn the_pending_request_is_handed_over_once() {
        let pending = PendingRecord::default();
        assert_eq!(pending.take(), None);
        pending.offer(parse_record_request(GOOD).unwrap());
        assert_eq!(pending.take().map(|r| r.step_key), Some("tai_mst_1".into()));
        assert_eq!(pending.take(), None, "taken once");
    }

    #[test]
    fn a_teach_step_ref_is_validated() {
        let ok = TeachStepRef {
            teach_session_id: "ts_1".into(),
            step_key: "tai_mst_1".into(),
        };
        assert!(ok.clone().validated().is_ok());
        let bad = TeachStepRef {
            step_key: "../x".into(),
            ..ok
        };
        assert_eq!(
            bad.validated().unwrap_err().to_string(),
            "invalid_request:step_key_invalid"
        );
    }

    #[test]
    fn a_teach_link_yields_the_session_and_nothing_else() {
        assert_eq!(
            parse_teach_open("rai-cowork://teach?id=ts_7f3a"),
            Ok(TeachOpen {
                session_id: "ts_7f3a".into()
            })
        );
        for (link, rule) in [
            ("rai-cowork://teach", "id"),
            ("rai-cowork://teach?id=", "id"),
            ("rai-cowork://teach?id=ts%2F..", "id"),
            ("rai-cowork://teach?id=a.b", "id"),
            ("rai-cowork://teach?id=a&id=b", "duplicate_param"),
            ("rai-cowork://teach?id=a&auto=1", "unknown_param"),
            ("rai-cowork://teach/x?id=a", "shape"),
            ("rai-cowork://teach?id=a#f", "shape"),
        ] {
            assert_eq!(
                parse_teach_open(link),
                Err(LinkError::Invalid(rule)),
                "{link}"
            );
        }
        let long = "a".repeat(MAX_ID_LEN + 1);
        assert!(parse_teach_open(&format!("rai-cowork://teach?id={long}")).is_err());
        // Each parser leaves the other's links alone (not reported as refused).
        assert_eq!(parse_teach_open(GOOD), Err(LinkError::NotRecord));
        assert!(record_event("rai-cowork://teach?id=ts_1").is_none());
        assert_eq!(
            parse_teach_open("https://teach?id=a"),
            Err(LinkError::NotRecord)
        );
    }

    #[test]
    fn the_pending_teach_link_is_handed_over_once() {
        let pending = PendingTeach::default();
        assert_eq!(pending.take(), None);
        pending.offer(parse_teach_open("rai-cowork://teach?id=ts_1").unwrap());
        pending.offer(parse_teach_open("rai-cowork://teach?id=ts_2").unwrap());
        assert_eq!(pending.take().map(|t| t.session_id), Some("ts_2".into()));
        assert_eq!(pending.take(), None, "taken once");
        let wire = serde_json::to_value(TeachOpen {
            session_id: "ts_1".into(),
        })
        .unwrap();
        assert_eq!(wire, serde_json::json!({ "session_id": "ts_1" }));
    }

    #[test]
    fn a_portal_path_is_joined_to_the_core_origin_only() {
        let base = "https://agentos.test:8443/api";
        assert_eq!(
            portal_url(base, "/workflows/new/ts_7f3a").unwrap().as_str(),
            "https://agentos.test:8443/workflows/new/ts_7f3a"
        );
        assert_eq!(
            portal_url(base, "/runs").unwrap().as_str(),
            "https://agentos.test:8443/runs"
        );
        for hostile in [
            "//evil.example/x",
            "https://evil.example/",
            "workflows",
            "/runs?x=1",
            "/runs#x",
            "/../etc",
            "/a/%2e%2e",
            "/",
            "/a//b",
        ] {
            assert!(portal_url(base, hostile).is_err(), "{hostile}");
        }
    }
}
