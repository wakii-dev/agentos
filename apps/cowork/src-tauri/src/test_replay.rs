//! `replay_test` — prove a recording on this machine without ever submitting
//! (spec teach-recorded-workflow-e2e R-6, D-6; spec mcp-enablement R-13; job
//! shape: handoff `…-stage-1-S1D.md` §1a).
//!
//! ```text
//! payload.stop_before_seq ─▶ replay.start{test_mode, stop_before_seq?, checks?, screenshot_on_failure?}
//!   success, stopped where told ─▶ download verified + uploaded ─▶ succeeded
//!   failed{failed_step_seq}     ─▶ screenshot uploaded          ─▶ failed  step_failed:<seq>:<reason>
//!   failed (no seq)             ─▶                              ─▶ failed  step_failed:<reason>
//!   account_mismatch{seq, key}  ─▶ nothing downloaded           ─▶ failed  account_mismatch:<seq>:<key>
//!   login_required              ─▶                              ─▶ degraded login_required
//!   check at/after the stop      ─▶ refused before the browser ─▶ failed  account_check_unreachable:<seq>
//!   every ending                ─▶ replay-report.json → report_upload (before the report frame)
//! ```
//!
//! `<reason>` is never the extension's raw text: [`reason_code`] keeps a
//! code-shaped string of a known family or says [`REASON_UNPARSEABLE`]
//! (TD-1157). The same code is the report's `reason_code`.
//!
//! "Every ending" is every ending once the enforcer let the job run (this module,
//! `job_kinds::run_allowed`'s own refusals). An enforcer refusal (`Deny` / `Ask`)
//! touches nothing — the report upload included; the server reads a missing
//! report as such (`replay_test_ingest`, `missing_ok`).
//!
//! Three rules:
//!
//! * **The commit point is the server's, stated, never guessed.** The payload
//!   MUST carry `stop_before_seq`: the seq of the submit step (the extension
//!   stops BEFORE it), or `null` for a recording that submits nothing. Absent ⇒
//!   the job fails here, before the browser is told anything.
//! * **No approval path exists for a test.** A `confirm` block, a standing
//!   approval, an answered question — none of them is consulted: this module
//!   never sends `replay.resume`, and `job_kinds::job_request` keeps the kind off
//!   the R-13 confirmation path.
//! * **A test that ran past its stop is a failure**, never a pass:
//!   `stopped_before_seq` must equal `stop_before_seq`.
//! * **A check the test cannot reach is refused, not skipped** (review CW-4): an
//!   account check bound at or after `stop_before_seq` would never run (the
//!   extension stops first), and "Chạy thử" would pass without checking the
//!   account. The job fails `account_check_unreachable:<seq>` before the browser
//!   is told anything.

use base64::Engine as _;

use crate::browser_job;
use crate::contracts::{EdgeJob, EdgeJobStatus};
use crate::http::CoreClient;
use crate::jobs::{self, Outcome};
use crate::profiles::ProfileSlot;
use crate::runtime::{DeviceRuntime, JobReport};

/// Payload key: the seq the test stops before, or `null` (read-only recording).
pub const STOP_BEFORE_SEQ: &str = "stop_before_seq";
/// Payload key: presigned PUT for the failure screenshot.
pub const SCREENSHOT_UPLOAD: &str = "screenshot_upload";
/// `error` of a test whose account check lies at/after its stop: `…:<seq>`.
pub const ACCOUNT_CHECK_UNREACHABLE: &str = "account_check_unreachable";
/// Payload key: presigned PUT for `replay-report.json`.
pub const REPORT_UPLOAD: &str = "report_upload";
/// The code when the page shows another account than the row's (R-8).
pub const ACCOUNT_MISMATCH: &str = "account_mismatch";
/// `error` prefix and `fail_reason` of a failed step: `step_failed:<seq>:<reason>`.
pub const STEP_FAILED: &str = "step_failed";
/// The code that replaces an extension `reason` this host cannot vouch for.
pub const REASON_UNPARSEABLE: &str = "reason_unparseable";
/// Longest reason code passed on (the server checks the same bound).
pub const MAX_REASON_LEN: usize = 128;
/// The families of `reason` the extension's replay emits (`apps/cowork-extension/src`
/// `replay.ts`, `replay-job.ts`, `account-check.ts`, `steps.ts` `StepError`, `cdp.ts`
/// `CdpError` codes, `sw.ts`). A code outside them is not passed on.
pub const REASON_PREFIXES: &[&str] = &[
    "step_",
    "steps_",
    "unsupported_action",
    "download_",
    "stop_before_seq_",
    "dynamic_param_missing",
    "account_check_",
    "invalid_",
    "paused_",
    "not_paused",
    "busy",
    "cancelled",
    "replay_detached",
    "page_exception",
    "event_timeout",
    "tab_",
    "attach_failed",
    "session_detached",
    "no_active_tab",
    "unknown",
];
/// Largest screenshot this host uploads (decoded bytes).
pub const MAX_SCREENSHOT_BYTES: usize = 700 * 1024;

type Body = serde_json::Map<String, serde_json::Value>;

/// What the payload says about the commit point.
pub fn stop_before_seq(job: &EdgeJob) -> Result<Option<u64>, &'static str> {
    match job.payload.get(STOP_BEFORE_SEQ) {
        Some(serde_json::Value::Null) => Ok(None),
        Some(value) => value.as_u64().map(Some).ok_or("payload:stop_before_seq"),
        None => Err("payload:stop_before_seq_missing"),
    }
}

/// The first account check a test stopping before `stop` can never reach.
pub fn unreachable_check(body: &Body, stop: Option<u64>) -> Option<u64> {
    let stop = stop?;
    body.get("checks")?
        .as_array()?
        .iter()
        .filter_map(|c| c.get("step_seq").and_then(serde_json::Value::as_u64))
        .filter(|seq| *seq >= stop)
        .min()
}

/// Runs a test replay in `slot`'s profile.
pub async fn run(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    slot: &ProfileSlot,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let report = |status: EdgeJobStatus, outcome: Outcome| JobReport {
        job: jobs::report(job, status, outcome, policy_version, hash.clone()),
        notice: None,
        recording: None,
    };
    let prepared = stop_before_seq(job)
        .and_then(|stop| crate::job_kinds::extension_body(job).map(|body| (stop, body)));
    let (stop, mut body) = match prepared {
        Ok(prepared) => prepared,
        Err(reason) => {
            upload_report(core, job, &refused_report(job, None)).await;
            return report(EdgeJobStatus::Failed, Outcome::failed(reason));
        }
    };
    if let Some(seq) = unreachable_check(&body, stop) {
        let reason = format!("{ACCOUNT_CHECK_UNREACHABLE}:{seq}");
        upload_report(core, job, &refused_report(job, Some(&reason))).await;
        return report(EdgeJobStatus::Failed, Outcome::failed(reason));
    }
    body.insert("test_mode".into(), serde_json::json!(true));
    if let Some(seq) = stop {
        body.insert(STOP_BEFORE_SEQ.into(), serde_json::json!(seq));
    }
    if job.payload.contains_key(SCREENSHOT_UPLOAD) {
        body.insert("screenshot_on_failure".into(), serde_json::json!(true));
    }
    // A page-reading recording asked for its page as chunks (R-18); they come
    // back with the answer and go to the same outcome path as a real run.
    let (answer, capture) = match runtime
        .bridge()
        .request_capture_in(slot, "replay.start", body)
        .await
    {
        Ok(answered) => answered,
        Err(err) => {
            upload_report(core, job, &refused_report(job, None)).await;
            return browser_job::unreachable_report(job, &err, policy_version, hash);
        }
    };
    let body = &answer.body;
    let shot_key = match body.get("screenshot") {
        Some(shot) if body.contains_key("failed_step_seq") => {
            upload_screenshot(core, job, shot).await
        }
        _ => None,
    };
    upload_report(core, job, &replay_report(job, body, shot_key.as_deref())).await;
    match body.get("status").and_then(|v| v.as_str()) {
        Some(ACCOUNT_MISMATCH) => {
            crate::edge::observe("test_replay", ACCOUNT_MISMATCH);
            report(
                EdgeJobStatus::Failed,
                Outcome::failed(mismatch_detail(body)),
            )
        }
        // With or without a seq: the generic path would store the raw reason.
        Some("failed") => report(EdgeJobStatus::Failed, Outcome::failed(step_failure(body))),
        Some("success") if !reached_stop(body, stop) => {
            crate::edge::observe("test_replay_stop_missed", job.job_id.as_str());
            report(
                EdgeJobStatus::Failed,
                Outcome::failed("test_replay:commit_point_not_reached"),
            )
        }
        _ => browser_job::finish(runtime, core, job, body, capture, policy_version, hash).await,
    }
}

/// `true` when a success ended exactly where it was told to (or ran to the end
/// of a recording with no commit point).
pub fn reached_stop(body: &Body, stop: Option<u64>) -> bool {
    body.get("stopped_before_seq").and_then(|v| v.as_u64()) == stop
}

/// `account_mismatch:<seq>:<key>` — the recording's own names, never a value.
pub fn mismatch_detail(body: &Body) -> String {
    let seq = body.get("step_seq").and_then(|v| v.as_u64());
    match (seq, mismatch_key(body)) {
        (Some(seq), Some(key)) => format!("{ACCOUNT_MISMATCH}:{seq}:{key}"),
        _ => ACCOUNT_MISMATCH.to_string(),
    }
}

fn mismatch_key(body: &Body) -> Option<&str> {
    body.get("key")
        .and_then(|v| v.as_str())
        .filter(|k| is_code(k))
}

/// `step_failed:<seq>:<reason>`, or `step_failed:<reason>` when no step was named.
pub fn step_failure(body: &Body) -> String {
    match body.get("failed_step_seq").and_then(|v| v.as_u64()) {
        Some(seq) => format!("{STEP_FAILED}:{seq}:{}", reason_code(body)),
        None => format!("{STEP_FAILED}:{}", reason_code(body)),
    }
}

/// The extension's `reason` as a bounded code (TD-1157): `[a-z0-9_:.-]`, at most
/// [`MAX_REASON_LEN`], of a family in [`REASON_PREFIXES`]. A `CdpError` carries
/// free text after `": "` (`cdp.ts`: `"<code>: <detail>"`, e.g. a page's exception
/// message) — only the code before it is kept. Anything else (missing, not a
/// string, free text, an unknown family) is [`REASON_UNPARSEABLE`], never the text.
pub fn reason_code(body: &Body) -> &str {
    let Some(raw) = body.get("reason").and_then(|v| v.as_str()) else {
        return REASON_UNPARSEABLE;
    };
    let code = raw.split_once(": ").map_or(raw, |(code, _detail)| code);
    let shaped = !code.is_empty()
        && code.len() <= MAX_REASON_LEN
        && code.bytes().all(|b| {
            b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'_' | b':' | b'.' | b'-')
        });
    if shaped && REASON_PREFIXES.iter().any(|p| code.starts_with(p)) {
        code
    } else {
        crate::edge::observe("test_replay_reason", REASON_UNPARSEABLE);
        REASON_UNPARSEABLE
    }
}

/// A short machine code: what the server stores and a person reads.
fn is_code(text: &str) -> bool {
    !text.is_empty()
        && text.len() <= 64
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-' | b':'))
}

/// `replay-report.json` (S1-D §1a): one row per recorded step — `ok` up to
/// where the run ended, `failed` for the step it ended ON, `skipped` for the
/// sign-in phase (`__login_phase_end`, not replayed in the person's own
/// session) and for everything after the end.
pub fn replay_report(
    job: &EdgeJob,
    body: &Body,
    screenshot_key: Option<&str>,
) -> serde_json::Value {
    let seq_of = |key: &str| body.get(key).and_then(|v| v.as_u64());
    let status = body.get("status").and_then(|v| v.as_str()).unwrap_or("");
    // (seq the run ended before or on, the step it failed ON, fail_reason)
    let (end, failed_at, fail_reason) = match status {
        "success" => (seq_of("stopped_before_seq"), None, None),
        "failed" => (
            seq_of("failed_step_seq"),
            seq_of("failed_step_seq"),
            Some(STEP_FAILED),
        ),
        ACCOUNT_MISMATCH => (
            seq_of("step_seq"),
            seq_of("step_seq"),
            Some(ACCOUNT_MISMATCH),
        ),
        "login_required" => (seq_of("at_seq"), None, Some(jobs::LOGIN_REQUIRED)),
        _ => return refused_report(job, None),
    };
    let ran_to_the_end = status == "success" && end.is_none();
    let reason = (status == "failed").then(|| reason_code(body));
    let error = match status {
        "failed" => reason.map(str::to_string),
        ACCOUNT_MISMATCH => Some(ACCOUNT_MISMATCH.to_string()),
        _ => None,
    };
    let start = login_phase_end(job);
    let steps: Vec<serde_json::Value> = recorded_steps(job)
        .enumerate()
        .map(|(index, (seq, action))| {
            let (state, row_error, shot) = if index < start {
                ("skipped", None, None)
            } else if failed_at == Some(seq) {
                ("failed", error.clone(), screenshot_key)
            } else if ran_to_the_end || end.is_some_and(|end| seq < end) {
                ("ok", None, None)
            } else {
                ("skipped", None, None)
            };
            serde_json::json!({
                "seq": seq, "action": action, "status": state,
                "error": row_error, "screenshot_object_key": shot,
            })
        })
        .collect();
    let mismatch: Vec<&str> = if status == ACCOUNT_MISMATCH {
        mismatch_key(body).into_iter().collect()
    } else {
        Vec::new()
    };
    serde_json::json!({
        "steps": steps,
        "failed_step_seq": failed_at,
        "fail_reason": fail_reason,
        "reason_code": reason,
        "account_mismatch": mismatch,
        "stopped_before_seq": seq_of("stopped_before_seq"),
    })
}

/// The report when nothing ran: every step `skipped`, with the reason (a
/// profile refusal) or none (the payload or the extension failed first).
pub fn refused_report(job: &EdgeJob, reason: Option<&str>) -> serde_json::Value {
    let steps: Vec<serde_json::Value> = recorded_steps(job)
        .map(|(seq, action)| {
            serde_json::json!({
                "seq": seq, "action": action, "status": "skipped",
                "error": null, "screenshot_object_key": null,
            })
        })
        .collect();
    serde_json::json!({
        "steps": steps, "failed_step_seq": null, "fail_reason": reason,
        "reason_code": null, "account_mismatch": [], "stopped_before_seq": null,
    })
}

/// Uploads the report of a test refused before it ran (`profile_*`).
pub async fn upload_refusal_report(core: &CoreClient, job: &EdgeJob, reason: &str) {
    upload_report(core, job, &refused_report(job, Some(reason))).await;
}

/// `(seq, action)` of each recorded step in the payload, in order.
fn recorded_steps(job: &EdgeJob) -> impl Iterator<Item = (u64, String)> + '_ {
    job.payload
        .get(jobs::payload::STEPS)
        .and_then(|v| v.as_array())
        .into_iter()
        .flatten()
        .filter_map(|step| {
            let seq = step.get("seq")?.as_u64()?;
            let action = step.get("action")?.as_str()?.to_string();
            Some((seq, action))
        })
}

/// Index of the first replayed step: after `__login_phase_end`, or 0 (the
/// extension's `replayStartIndex`).
fn login_phase_end(job: &EdgeJob) -> usize {
    recorded_steps(job)
        .position(|(_, action)| action == "__login_phase_end")
        .map_or(0, |at| at + 1)
}

/// PUTs `value` as JSON to `report_upload`. Logged by outcome only: a report
/// that cannot be uploaded does not change the job's own verdict.
async fn upload_report(core: &CoreClient, job: &EdgeJob, value: &serde_json::Value) {
    let detail = match jobs::upload_target_at(job, REPORT_UPLOAD) {
        Err(_) => "no_target",
        Ok(target) => match serde_json::to_vec(value) {
            Err(_) => "encode",
            Ok(bytes) => match core
                .put_bytes("edge.test_report", &target.url, bytes, &target.content_type)
                .await
            {
                Ok(()) => "uploaded",
                Err(_) => "upload_failed",
            },
        },
    };
    crate::edge::observe("test_replay_report", detail);
}

/// Decodes and PUTs the screenshot; its object key when it was uploaded.
async fn upload_screenshot(
    core: &CoreClient,
    job: &EdgeJob,
    shot: &serde_json::Value,
) -> Option<String> {
    let target = jobs::upload_target_at(job, SCREENSHOT_UPLOAD).ok()?;
    let Some(bytes) = decode_screenshot(shot) else {
        crate::edge::observe("test_replay_screenshot", "invalid");
        return None;
    };
    match core
        .put_bytes("edge.screenshot", &target.url, bytes, &target.content_type)
        .await
    {
        Ok(()) => Some(target.object_key),
        Err(_) => {
            crate::edge::observe("test_replay_screenshot", "upload_failed");
            None
        }
    }
}

/// The picture's bytes: `{format: "jpeg", data: <base64>}`, a JPEG (SOI marker)
/// of at most [`MAX_SCREENSHOT_BYTES`]. Anything else is not uploaded.
pub fn decode_screenshot(shot: &serde_json::Value) -> Option<Vec<u8>> {
    if shot.get("format").and_then(|v| v.as_str()) != Some("jpeg") {
        return None;
    }
    let data = shot.get("data").and_then(|v| v.as_str())?;
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(data)
        .ok()?;
    (bytes.len() <= MAX_SCREENSHOT_BYTES && bytes.starts_with(&[0xFF, 0xD8])).then_some(bytes)
}

#[cfg(test)]
#[path = "test_replay_tests.rs"]
mod tests;
