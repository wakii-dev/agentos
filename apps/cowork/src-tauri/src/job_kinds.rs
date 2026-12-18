//! What runs a job once the enforcer allowed it — per kind, in the right
//! browser profile (spec teach-recorded-workflow-e2e R-6, R-13, R-20; split
//! from `runtime.rs` for its size budget).
//!
//! | kind | level | does | never |
//! |---|---|---|---|
//! | `replay_web` | per step | replay; a confirmable submit pauses (mcp R-13) | — |
//! | `replay_test` | ≤ 2 | replay up to the commit point, then stop ([`crate::test_replay`]) | submits, asks for approval |
//! | `session_probe` | 0 | open the origin, `detectLogin`, close the tab when ok | clicks, types, downloads |
//! | `open_login` | 0 | open the sign-in page in the job's profile, tell the person which row | needs the extension |
//!
//! | `file_list` / `file_upload` / `file_move` | ≤ 2 | [`crate::folder_jobs`] | see there |
//!
//! The profile comes first ([`crate::profiles::job_profile`]): a job that names
//! none is `profile_missing` (degraded with that code, S1-D §1 — a server defect), an isolated profile
//! whose extension does not connect is `profile_unavailable` (degraded, a
//! person can install it) — and a job NEVER runs in a profile it did not name.

use std::time::{Duration, Instant};

use url::Url;

use crate::chrome::Launch;
use crate::contracts::{EdgeJob, EdgeJobKind, EdgeJobStatus};
use crate::enforcer::{self, Decision, JobRequest};
use crate::http::CoreClient;
use crate::jobs::{self, Outcome};
use crate::profiles::{self, JobProfile, ProfileSlot};
use crate::runtime::{DeviceRuntime, JobReport};

/// Highest level a `session_probe` / `open_login` may carry: L0, read only.
pub const LOGIN_KIND_MAX_LEVEL: u8 = 0;
/// Highest level a `replay_test` may carry (spec D-6: "L≤2, đọc").
pub const REPLAY_TEST_MAX_LEVEL: u8 = 2;
/// `error` when a read-only kind carries a file path or a download folder.
pub const READ_ONLY_PAYLOAD: &str = "payload:read_only_kind";

/// Poll period while an isolated profile's extension connects.
const CONNECT_POLL: Duration = Duration::from_millis(250);

/// Which kinds this build can actually run.
pub fn is_supported(kind: &EdgeJobKind) -> bool {
    matches!(
        kind,
        EdgeJobKind::ReplayWeb
            | EdgeJobKind::RecordWeb
            | EdgeJobKind::FileRead
            | EdgeJobKind::ReplayTest
            | EdgeJobKind::SessionProbe
            | EdgeJobKind::OpenLogin
            | EdgeJobKind::FileList
            | EdgeJobKind::FileUpload
            | EdgeJobKind::FileMove
    )
}

/// The enforcer's input. The three kinds of R-6/R-13 never submit, so a
/// `confirm` block on them lifts nothing: they are decided at their own level
/// against `max_level`, and never reach the R-13 confirmation path.
pub fn job_request(job: &EdgeJob) -> JobRequest {
    let mut request = jobs::job_request(job);
    request.web = crate::web_scope::scope_of(job);
    request.folder = crate::folder_scope::scope_of(job);
    if never_submits(job.kind) {
        request.write_confirm = false;
        request.confirm_invalid = false;
    }
    request
}

fn never_submits(kind: EdgeJobKind) -> bool {
    matches!(
        kind,
        EdgeJobKind::ReplayTest | EdgeJobKind::SessionProbe | EdgeJobKind::OpenLogin
    )
}

/// The per-kind ceiling on top of the pack (`None` = within it).
pub fn kind_refusal(job: &EdgeJob) -> Option<&'static str> {
    let request = jobs::job_request(job);
    match job.kind {
        EdgeJobKind::SessionProbe | EdgeJobKind::OpenLogin => {
            if request.level > LOGIN_KIND_MAX_LEVEL {
                Some(enforcer::LEVEL_EXCEEDED)
            } else if !request.reads.is_empty() || !request.writes.is_empty() {
                Some(READ_ONLY_PAYLOAD)
            } else {
                None
            }
        }
        EdgeJobKind::ReplayTest if request.level > REPLAY_TEST_MAX_LEVEL => {
            Some(enforcer::LEVEL_EXCEEDED)
        }
        _ => None,
    }
}

/// `error` → failed, `degrade_reason` → degraded, else succeeded.
pub fn status_of(outcome: &Outcome) -> EdgeJobStatus {
    if outcome.error.is_some() {
        EdgeJobStatus::Failed
    } else if outcome.degrade_reason.is_some() {
        EdgeJobStatus::Degraded
    } else {
        EdgeJobStatus::Succeeded
    }
}

/// Payload key: the account checks of the step (spec R-8, S1-D §1a):
/// `[{key, step_seq, op, expected}]` — `expected` is the row's value, `op` the
/// contract's `RecordingParamCheck.op` (`equals` | `contains`; absent = `equals`).
pub const ACCOUNT_CHECKS: &str = "account_checks";
/// Most account checks one step may carry.
pub const MAX_ACCOUNT_CHECKS: usize = 20;
/// Longest expected account value, in characters.
pub const MAX_EXPECTED_CHARS: usize = 512;

/// `replay.start`'s body for a replaying kind: the payload members the
/// extension may know (`jobs::browser_request_body`), `tab` when it is
/// `"dedicated"` (R-6, [`jobs::pace`]), `capture: "native"` when it reads a
/// page (R-18, [`jobs::native_capture::advertise`]), plus the account checks as
/// the extension reads them (`checks: [{step_seq, key, op, expected}]`).
///
/// A malformed `account_checks` is refused (`payload:account_checks`), never
/// dropped: running without the check is exactly the wrong-account download R-8
/// exists to prevent.
pub fn extension_body(
    job: &EdgeJob,
) -> Result<serde_json::Map<String, serde_json::Value>, &'static str> {
    let mut body = jobs::browser_request_body(job);
    // R-6: `tab` is forwarded only once it reads as the one allowed value;
    // `pace` is checked here too (the host spaces the job, the extension never
    // sees it) so a bad one fails the job instead of being ignored.
    if let Some(tab) = jobs::pace::read_tab(job)? {
        body.insert(jobs::payload::TAB.into(), serde_json::json!(tab));
    }
    jobs::pace::read_pace(job)?;
    // R-18/R-19: a page-reading job asks for the page as `replay.chunk` frames.
    jobs::native_capture::advertise(job, &mut body);
    let Some(raw) = job.payload.get(ACCOUNT_CHECKS) else {
        return Ok(body);
    };
    const BAD: &str = "payload:account_checks";
    let items = raw.as_array().ok_or(BAD)?;
    if items.len() > MAX_ACCOUNT_CHECKS {
        return Err(BAD);
    }
    let mut checks = Vec::with_capacity(items.len());
    for item in items {
        let key = item.get("key").and_then(|v| v.as_str()).ok_or(BAD)?;
        let seq = item.get("step_seq").and_then(|v| v.as_u64()).ok_or(BAD)?;
        let expected = item.get("expected").and_then(|v| v.as_str()).ok_or(BAD)?;
        let op = match item.get("op") {
            None => "equals",
            Some(v) => match v.as_str() {
                Some(op @ ("equals" | "contains")) => op,
                _ => return Err(BAD),
            },
        };
        let key_ok = !key.is_empty()
            && key.len() <= 64
            && key
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'));
        let expected_ok = !expected.trim().is_empty()
            && expected.chars().count() <= MAX_EXPECTED_CHARS
            && !expected.chars().any(char::is_control);
        if !key_ok || !expected_ok {
            return Err(BAD);
        }
        checks.push(serde_json::json!({
            "step_seq": seq, "key": key, "op": op, "expected": expected,
        }));
    }
    body.insert("checks".into(), serde_json::Value::Array(checks));
    Ok(body)
}

/// Runs a job the enforcer did not deny.
pub async fn run_allowed(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    decision: Decision,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let done = |outcome: Outcome, notice: Option<String>| JobReport {
        job: jobs::report(
            job,
            status_of(&outcome),
            outcome,
            policy_version,
            hash.clone(),
        ),
        notice,
        recording: None,
    };
    if !is_supported(&job.kind) {
        return done(Outcome::degraded(jobs::UNSUPPORTED_KIND), None);
    }
    // An effect the grants do not already authorise needs a person: the
    // enforcer answers `Ask` (`write_effects = "ask"`, or a delete/send under
    // `"grant"`) and until a person answers the job is not run — it degrades
    // rather than proceeding. A write into a folder the person granted does not
    // come through here: `decide` answers `Allow`, the grant IS the approval.
    if let Decision::Ask { .. } = decision {
        return done(Outcome::degraded(enforcer::WRITE_DENIED), None);
    }
    if let Some(reason) = kind_refusal(job) {
        // The host's own refusal of an allowed job: a test still leaves its report.
        leave_refusal_report(core, job, reason).await;
        return done(Outcome::degraded(reason), None);
    }
    let profile = match profiles::job_profile(job) {
        Ok(profile) => profile,
        Err(reason) => {
            // Degraded with the named code (S1-D §1): a hard denial server-side.
            crate::edge::observe("job_profile_refused", reason);
            leave_refusal_report(core, job, reason).await;
            return done(Outcome::degraded(reason), None);
        }
    };
    if job.kind == EdgeJobKind::OpenLogin {
        let (outcome, notice) = open_login(runtime, job, &profile).await;
        return done(outcome, notice);
    }
    // The extension of a profile serves one job at a time: this one takes its
    // turn instead of meeting `busy`. Held to the end of this function — through
    // an R-13 confirmation or a code the person types — and released when the
    // job's report is built (or its task is aborted).
    let _turn = if profiles::needs_profile(job.kind) || job.kind == EdgeJobKind::RecordWeb {
        match runtime.queue().acquire(job, &profile.slot).await {
            Ok(turn) => Some(turn),
            Err(reason) => {
                crate::edge::observe("job_queue_refused", reason);
                leave_refusal_report(core, job, reason).await;
                return done(
                    Outcome::degraded(reason),
                    Some(jobs::queue_notice(job, reason)),
                );
            }
        }
    } else {
        None
    };
    if profiles::needs_profile(job.kind)
        && let Err(reason) = ensure_connected(runtime, &profile.slot).await
    {
        crate::edge::observe("job_profile_unavailable", job.job_id.as_str());
        leave_refusal_report(core, job, reason).await;
        return done(Outcome::degraded(reason), None);
    }
    let slot = &profile.slot;
    // mcp R-13: past the ceiling only by pausing before the submit and asking.
    // `job_request` above keeps every kind but `replay_web` off this path.
    if decision == Decision::Confirm {
        return crate::write_confirm_run::run(runtime, core, job, slot, policy_version, hash).await;
    }
    match job.kind {
        EdgeJobKind::ReplayWeb | EdgeJobKind::RecordWeb => {
            crate::browser_job::run(runtime, core, job, slot, policy_version, hash).await
        }
        EdgeJobKind::ReplayTest => {
            crate::test_replay::run(runtime, core, job, slot, policy_version, hash).await
        }
        EdgeJobKind::SessionProbe => done(session_probe(runtime, job, slot).await, None),
        EdgeJobKind::FileRead => {
            crate::runtime::run_file_read(runtime, core, job, policy_version, hash).await
        }
        EdgeJobKind::FileList | EdgeJobKind::FileUpload | EdgeJobKind::FileMove => {
            done(crate::folder_jobs::run(runtime, core, job).await, None)
        }
        // Unreachable: `is_supported` above refused these.
        EdgeJobKind::FileWrite | EdgeJobKind::DesktopAction | EdgeJobKind::OpenLogin => {
            done(Outcome::degraded(jobs::UNSUPPORTED_KIND), None)
        }
    }
}

/// A test replay refused for its profile still leaves its report (S1-D §1a
/// "ALWAYS"); other kinds have none.
async fn leave_refusal_report(core: &CoreClient, job: &EdgeJob, reason: &str) {
    if job.kind == EdgeJobKind::ReplayTest {
        crate::test_replay::upload_refusal_report(core, job, reason).await;
    }
}

/// Makes sure the extension of `slot`'s profile is connected.
///
/// The default profile is left to the request itself (an absent extension is
/// `extension_missing`, as before R-20). An isolated profile gets its directory
/// (0700) and, when its extension is not connected yet, its own Chrome — then a
/// bounded wait for that extension to register. Still nothing ⇒
/// [`profiles::PROFILE_UNAVAILABLE`]; the default profile is never used instead.
pub async fn ensure_connected(
    runtime: &DeviceRuntime,
    slot: &ProfileSlot,
) -> Result<(), &'static str> {
    let ProfileSlot::Isolated(key) = slot else {
        return Ok(());
    };
    let bridge = runtime.bridge();
    if bridge.is_connected_in(slot) {
        return Ok(());
    }
    let host = runtime.profile_host();
    let store = host.store().ok_or(profiles::PROFILE_UNAVAILABLE)?;
    let dir = store.ensure(key).map_err(|detail| {
        crate::edge::observe("profile_dir_failed", &detail);
        profiles::PROFILE_UNAVAILABLE
    })?;
    let launch = Launch {
        user_data_dir: Some(dir),
        url: None,
    };
    if let Err(detail) = host.launch(launch).await {
        crate::edge::observe("profile_chrome_launch_failed", &detail);
        return Err(profiles::PROFILE_UNAVAILABLE);
    }
    let deadline = Instant::now() + host.connect_wait();
    while Instant::now() < deadline {
        if bridge.is_connected_in(slot) {
            return Ok(());
        }
        tokio::time::sleep(CONNECT_POLL).await;
    }
    Err(profiles::PROFILE_UNAVAILABLE)
}

/// Payload key: the page a login kind opens (S1-D §1b/§1c).
pub const LOGIN_URL: &str = "url";
/// Payload key: the sign-in notice line, already worded by the server.
pub const LOGIN_LABEL: &str = "label";

/// The page a login kind opens: `payload.url` when set, else the origin —
/// and only ever on the job's origin, which the enforcer checked against the
/// pack's allowlist (a `start_url` elsewhere is refused, not followed).
pub fn login_kind_url(job: &EdgeJob) -> Result<Url, &'static str> {
    let origin = job
        .payload
        .get(jobs::payload::ORIGIN)
        .and_then(|v| v.as_str())
        .and_then(|raw| Url::parse(raw).ok())
        .filter(|url| jobs::is_navigable_url(url.as_str()))
        .ok_or("payload:origin")?;
    // S1-D §1b/§1c name it `url`; `start_url` is the older spelling.
    let page = [LOGIN_URL, jobs::payload::START_URL]
        .iter()
        .find_map(|key| job.payload.get(*key).and_then(|v| v.as_str()));
    match page {
        None => Ok(origin),
        Some(raw) => {
            let url = Url::parse(raw).map_err(|_| "payload:start_url")?;
            if !jobs::is_navigable_url(url.as_str()) || url.origin() != origin.origin() {
                return Err("payload:start_url_origin");
            }
            Ok(url)
        }
    }
}

/// `open_login`: the sign-in page in the job's profile — the person's normal
/// Chrome for the default profile, the row's own Chrome for an isolated one —
/// and a notice naming the row ("Đăng nhập cho: Đà Nẵng"). Needs no extension:
/// a person signs in, nothing is driven.
async fn open_login(
    runtime: &DeviceRuntime,
    job: &EdgeJob,
    profile: &JobProfile,
) -> (Outcome, Option<String>) {
    let url = match login_kind_url(job) {
        Ok(url) => url,
        Err(reason) => return (Outcome::failed(reason), None),
    };
    let host = runtime.profile_host();
    let user_data_dir = match &profile.slot {
        ProfileSlot::Default => None,
        // `job_profile` never yields it; a job naming no placeable profile is refused.
        ProfileSlot::Unidentified => {
            return (Outcome::degraded(profiles::PROFILE_MISSING), None);
        }
        ProfileSlot::Isolated(key) => {
            let Some(store) = host.store() else {
                return (Outcome::degraded(profiles::PROFILE_UNAVAILABLE), None);
            };
            match store.ensure(key) {
                Ok(dir) => Some(dir),
                Err(detail) => {
                    crate::edge::observe("profile_dir_failed", &detail);
                    return (Outcome::degraded(profiles::PROFILE_UNAVAILABLE), None);
                }
            }
        }
    };
    let launch = Launch {
        user_data_dir,
        url: Some(url.to_string()),
    };
    if let Err(detail) = host.launch(launch).await {
        crate::edge::observe("open_login_launch_failed", &detail);
        return (Outcome::failed(format!("open_login:{detail}")), None);
    }
    (Outcome::default(), Some(login_notice(job, profile, &url)))
}

/// The OS notice: the server's line (`payload.label`, "Đăng nhập cho: Đà Nẵng"),
/// else "Đăng nhập cho: <row label>", else the site. Bounded, no control
/// characters — it is shown by the OS and kept in its notification centre.
pub fn login_notice(job: &EdgeJob, profile: &JobProfile, url: &Url) -> String {
    let clean = |text: &str| {
        let text = text.trim();
        (!text.is_empty() && text.chars().count() <= 160 && !text.chars().any(char::is_control))
            .then(|| text.to_string())
    };
    if let Some(line) = job
        .payload
        .get(LOGIN_LABEL)
        .and_then(|v| v.as_str())
        .and_then(clean)
    {
        return line;
    }
    match profile.label.as_deref().and_then(clean) {
        Some(label) => format!("Đăng nhập cho: {label}"),
        None => jobs::record_login_notice(url.host_str()),
    }
}

/// `session_probe`: is the session at the origin alive in this profile?
/// `ok` ⇒ succeeded; `login_required` ⇒ degraded `login_required` (the server
/// notifies and queues `open_login`; no notice here, it would be a duplicate).
async fn session_probe(runtime: &DeviceRuntime, job: &EdgeJob, slot: &ProfileSlot) -> Outcome {
    let url = match login_kind_url(job) {
        Ok(url) => url,
        Err(reason) => return Outcome::failed(reason),
    };
    let mut body = serde_json::Map::new();
    body.insert("job_id".into(), serde_json::json!(job.job_id.as_str()));
    body.insert("url".into(), serde_json::json!(url.as_str()));
    let answer = match runtime.bridge().request_in(slot, "probe.start", body).await {
        Ok(answer) => answer,
        Err(err) => {
            return Outcome::degraded(if err.code() == "native_app_not_running" {
                jobs::EXTENSION_MISSING
            } else {
                "extension_unavailable"
            });
        }
    };
    read_probe_done(&answer.body)
}

/// A `probe.done` body as an outcome. Anything but the three answers is a
/// protocol failure, never "ok".
pub fn read_probe_done(body: &serde_json::Map<String, serde_json::Value>) -> Outcome {
    match body.get("status").and_then(|v| v.as_str()) {
        Some("ok") => Outcome::default(),
        Some("login_required") => Outcome::degraded(jobs::LOGIN_REQUIRED),
        Some("failed") => {
            // A code only (`[a-z0-9_:]`, ≤ 64): the reason is stored and shown.
            let reason = body
                .get("reason")
                .and_then(|v| v.as_str())
                .filter(|r| {
                    r.len() <= 64
                        && r.bytes().all(|b| {
                            b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b':'
                        })
                })
                .unwrap_or("unknown");
            Outcome::failed(format!("probe:{reason}"))
        }
        other => Outcome::failed(format!("probe:status:{}", other.unwrap_or("missing"))),
    }
}

#[cfg(test)]
#[path = "job_kinds_tests.rs"]
pub(crate) mod tests;
