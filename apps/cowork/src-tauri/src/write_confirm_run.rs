//! Running a form submit that must be confirmed first (spec mcp-enablement R-13).
//!
//! Reached only from [`crate::enforcer::Decision::Confirm`]. The order is the
//! whole point:
//!
//! ```text
//! replay.start{stop_before_seq} ─▶ paused{filled} ─▶ filled == summary?
//!     ─▶ approval_request (+ notification) ─▶ approval_result{approved, approval_ref}
//!     ─▶ reference verifies (pinned key, bindings, expiry) ─▶ replay.resume ─▶ report
//! ```
//!
//! Every other branch ends in `replay.cancel` and a degraded report with a named
//! reason ([`crate::write_confirm`]) — the commit step (`seq >= before_seq`)
//! never runs without a reference that verified on this machine.

use std::time::Duration;

use crate::browser_job;
use crate::contracts::schemas::EdgeFrameApprovalResultDecision as Verdict;
use crate::contracts::{EdgeJob, EdgeJobStatus};
use crate::edge;
use crate::http::CoreClient;
use crate::jobs::{self, Outcome};
use crate::profiles::ProfileSlot;
use crate::runtime::{DeviceRuntime, JobReport};
use crate::write_confirm::{self as wc, RefBinding, WriteConfirm};
use crate::write_gate::PendingAsk;

/// How long a `replay.cancel` may take. The extension answers at once; a
/// bridge that went away fails fast. Bounded so a dead extension cannot hold
/// the job's report back.
pub const CANCEL_TIMEOUT: Duration = Duration::from_secs(10);

/// Fills the form, asks, and submits only on a verified reference.
pub async fn run(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    slot: &ProfileSlot,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let degraded = |reason: &str| JobReport {
        job: jobs::report(
            job,
            EdgeJobStatus::Degraded,
            Outcome::degraded(reason),
            policy_version,
            hash.clone(),
        ),
        notice: None,
        recording: None,
    };
    // The enforcer only answers `Confirm` for a block that parsed; re-read here
    // rather than threaded through, and refused the same way if it somehow is not.
    let confirm = match wc::read_confirm(&job.payload) {
        Ok(confirm) => confirm,
        Err(detail) => {
            edge::observe("write_confirm_invalid", detail);
            return degraded(crate::enforcer::LEVEL_EXCEEDED);
        }
    };
    let Some(link) = runtime.link() else {
        return degraded(crate::policy::PolicyError::DEGRADE_REASON);
    };
    let level = jobs::job_request(job).level;

    // 1. Fill, stop in front of the commit step.
    let mut body = match crate::job_kinds::extension_body(job) {
        Ok(body) => body,
        Err(reason) => return degraded(reason),
    };
    body.insert(
        "stop_before_seq".into(),
        serde_json::json!(confirm.before_seq),
    );
    // A paused replay finishes under `replay.resume`, so its page would not come
    // back under this request's id: a confirmed submit keeps the download path
    // for any `capture_page` (R-19 — an extension without the flag downloads).
    body.remove(jobs::native_capture::CAPTURE_KEY);
    let bridge = runtime.bridge();
    let answer = match bridge.request_in(slot, "replay.start", body).await {
        Ok(answer) => answer,
        Err(err) => return browser_job::unreachable_report(job, &err, policy_version, hash),
    };
    if !wc::is_paused(&answer.body) {
        // Login needed or a failed step before the commit point: nothing was
        // submitted, so the ordinary outcome stands. A "success" here means the
        // extension ran past the pause it was told to make — never reported as
        // a success.
        if answer.body.get("status").and_then(|v| v.as_str()) == Some("success") {
            edge::observe("write_confirm_not_paused", job.job_id.as_str());
            return JobReport {
                job: jobs::report(
                    job,
                    EdgeJobStatus::Failed,
                    Outcome::failed("write_confirm:not_paused"),
                    policy_version,
                    hash,
                ),
                notice: None,
                recording: None,
            };
        }
        return browser_job::finish(runtime, core, job, &answer.body, None, policy_version, hash)
            .await;
    }

    // 2. What was filled is what the person will be shown.
    if let Err(detail) = wc::check_filled(&confirm, &answer.body) {
        edge::observe("write_confirm_mismatch", detail);
        cancel(runtime, job, slot).await;
        return degraded(wc::WRITE_CONFIRM_MISMATCH);
    }

    // 3. Ask, and wait — bounded.
    let now = chrono::Utc::now();
    let expires_at = wc::deadline(&confirm, job, now);
    let wait = (expires_at - now).to_std().unwrap_or(Duration::ZERO);
    let gate = runtime.approvals();
    let job_id = job.job_id.as_str().to_string();
    let waiting = gate.ask(ask(job, level, &confirm, expires_at));
    let verdict = match tokio::time::timeout(wait, waiting).await {
        Ok(Ok(answer)) => answer,
        // Deadline, or the waiter was replaced/dropped: nobody said yes.
        Ok(Err(_)) | Err(_) => {
            gate.withdraw(&job_id);
            cancel(runtime, job, slot).await;
            return degraded(wc::WRITE_CONFIRM_TIMEOUT);
        }
    };

    // 4. Only an approval with a reference that verifies HERE resumes.
    let reason = match verdict.decision {
        Verdict::Rejected => Some(wc::WRITE_NOT_CONFIRMED),
        Verdict::Expired => Some(wc::WRITE_CONFIRM_TIMEOUT),
        Verdict::Approved => {
            let binding = RefBinding::for_job(job, &link.device_id, level, &confirm);
            let echoed = verdict
                .decision_hash
                .as_deref()
                .is_none_or(|h| h == confirm.summary_hash);
            let verified = if echoed {
                wc::verify_ref(
                    verdict.approval_ref.as_ref(),
                    &link.server_signing_key,
                    &binding,
                    chrono::Utc::now(),
                )
            } else {
                Err("decision_hash_echo")
            };
            // Single use: a reference already acted on is refused (review Pass 2).
            let verified = verified.and_then(|()| {
                let raw = verdict.approval_ref.as_ref().ok_or("ref_missing")?;
                let (approval_id, expires_at) = wc::ref_identity(raw).ok_or("ref_shape")?;
                if gate.consume_ref(&approval_id, expires_at, chrono::Utc::now()) {
                    Ok(())
                } else {
                    Err("ref_reused")
                }
            });
            match verified {
                Ok(()) => None,
                Err(detail) => {
                    edge::observe("write_ref_invalid", detail);
                    Some(wc::WRITE_REF_INVALID)
                }
            }
        }
    };
    if let Some(reason) = reason {
        cancel(runtime, job, slot).await;
        return degraded(reason);
    }

    // 5. Submit and read back, through the ordinary outcome path.
    let mut resume = serde_json::Map::new();
    resume.insert("job_id".into(), serde_json::json!(job_id));
    match bridge.request_in(slot, "replay.resume", resume).await {
        Ok(answer) => {
            browser_job::finish(runtime, core, job, &answer.body, None, policy_version, hash).await
        }
        Err(err) => browser_job::unreachable_report(job, &err, policy_version, hash),
    }
}

/// The question, as the channel will send it.
fn ask(
    job: &EdgeJob,
    level: u8,
    confirm: &WriteConfirm,
    expires_at: chrono::DateTime<chrono::Utc>,
) -> PendingAsk {
    PendingAsk {
        job_id: job.job_id.as_str().to_string(),
        kind: job.kind,
        level,
        summary: wc::summary_text(confirm),
        origin: Some(confirm.origin.clone()),
        decision_hash: confirm.summary_hash.clone(),
        expires_at,
        notice: wc::notice(confirm),
    }
}

/// Releases the paused tab. Its answer is not waited on past [`CANCEL_TIMEOUT`]
/// and does not change the report: the submit has not happened either way.
async fn cancel(runtime: &DeviceRuntime, job: &EdgeJob, slot: &ProfileSlot) {
    let mut body = serde_json::Map::new();
    body.insert("job_id".into(), serde_json::json!(job.job_id.as_str()));
    let bridge = runtime.bridge();
    match tokio::time::timeout(
        CANCEL_TIMEOUT,
        bridge.request_in(slot, "replay.cancel", body),
    )
    .await
    {
        Ok(Ok(_)) => {}
        Ok(Err(err)) => edge::observe("write_confirm_cancel_failed", err.code()),
        Err(_) => edge::observe("write_confirm_cancel_failed", "timeout"),
    }
}

#[cfg(test)]
#[path = "write_confirm_run_tests.rs"]
mod tests;
