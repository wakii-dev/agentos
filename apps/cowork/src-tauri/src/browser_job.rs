//! A browser job: the extension runs it, this host turns its answer into a
//! report — and verifies + uploads a download the browser claims to have made.
//!
//! Split from `runtime.rs` (size budget, §6.2) when R-13 needed the same answer
//! handling for a replay that resumes after a confirmation
//! (`crate::write_confirm_run`): one outcome path, two callers.
//!
//! A page read natively (spec cowork-sheet-row-enrich R-18) arrives as chunks
//! instead of a download; once verified it is written into the same granted
//! folder and leaves through the same tail as a download ([`upload_granted`]).

use crate::contracts::{EdgeJob, EdgeJobKind, EdgeJobStatus};
use crate::http::CoreClient;
use crate::jobs::{self, ExtensionOutcome, Outcome, form_result, native_capture};
use crate::profiles::ProfileSlot;
use crate::runtime::{DeviceRuntime, JobReport};

/// Hands a browser job to the extension and turns its answer into a report.
/// `slot` is the Chrome profile the job named (spec teach-recorded-workflow-e2e
/// R-20); it is never served by another profile's extension.
pub async fn run(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    slot: &ProfileSlot,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let (kind, body) = if job.kind == EdgeJobKind::RecordWeb {
        ("record.start", Ok(jobs::browser_request_body(job)))
    } else {
        // R-8: a replay carries the row's account checks to the extension.
        ("replay.start", crate::job_kinds::extension_body(job))
    };
    let body = match body {
        Ok(body) => body,
        Err(reason) => {
            return JobReport {
                job: jobs::report(
                    job,
                    EdgeJobStatus::Failed,
                    Outcome::failed(reason),
                    policy_version,
                    hash,
                ),
                notice: None,
                recording: None,
            };
        }
    };
    match runtime.bridge().request_capture_in(slot, kind, body).await {
        Ok((answer, capture)) => {
            finish(
                runtime,
                core,
                job,
                &answer.body,
                capture,
                policy_version,
                hash,
            )
            .await
        }
        Err(err) => unreachable_report(job, &err, policy_version, hash),
    }
}

/// The report when the extension could not be asked at all.
pub fn unreachable_report(
    job: &EdgeJob,
    err: &crate::native::NativeError,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let reason = if err.code() == "native_app_not_running" {
        jobs::EXTENSION_MISSING
    } else {
        "extension_unavailable"
    };
    JobReport {
        job: jobs::report(
            job,
            EdgeJobStatus::Degraded,
            Outcome::degraded(reason),
            policy_version,
            hash,
        ),
        notice: Some("Chưa kết nối được tiện ích trình duyệt.".into()),
        recording: None,
    }
}

/// Turns the extension's final `*.done` body into the job's report.
///
/// `capture` is the page chunks received for this request
/// ([`crate::bridge::ExtensionBridge::request_capture_in`]); `None` from a
/// caller that never asked for them.
pub async fn finish(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    body: &serde_json::Map<String, serde_json::Value>,
    capture: Option<native_capture::Assembly>,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let reported = |outcome: Outcome| JobReport {
        job: jobs::report(
            job,
            status_of(&outcome),
            outcome,
            policy_version,
            hash.clone(),
        ),
        notice: None,
        recording: None,
    };
    // H12 §5: a broken chunk fails the job, whatever the `*.done` says next.
    if capture
        .as_ref()
        .is_some_and(native_capture::Assembly::is_invalid)
    {
        return reported(Outcome::failed(native_capture::CAPTURE_CHUNK_INVALID));
    }
    if body.get("status").and_then(|v| v.as_str()) == Some(crate::test_replay::ACCOUNT_MISMATCH) {
        // R-8: signed in as another account — stopped before the download, and
        // a person resolves it (signs out, signs in as the row's account).
        let mut outcome = Outcome::degraded(crate::test_replay::ACCOUNT_MISMATCH);
        outcome.error = Some(crate::test_replay::mismatch_detail(body));
        return JobReport {
            job: jobs::report(job, EdgeJobStatus::Degraded, outcome, policy_version, hash),
            notice: None,
            recording: None,
        };
    }
    match jobs::read_extension_outcome(body) {
        ExtensionOutcome::LoginRequired { system } => JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Degraded,
                Outcome::degraded(jobs::LOGIN_REQUIRED),
                policy_version,
                hash,
            ),
            notice: Some(jobs::login_notice(job, system.as_deref())),
            recording: None,
        },
        ExtensionOutcome::ManualInputRequired { system } => JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Degraded,
                Outcome::degraded(jobs::MANUAL_INPUT_REQUIRED),
                policy_version,
                hash,
            ),
            notice: Some(jobs::manual_input_notice(job, system.as_deref())),
            recording: None,
        },
        ExtensionOutcome::Failed { reason } => JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Failed,
                Outcome::failed(reason),
                policy_version,
                hash,
            ),
            notice: None,
            recording: None,
        },
        ExtensionOutcome::Recorded { steps, .. } => {
            // `record_web` IS an artifact kind server-side
            // (`activities/edge_dispatch.py::ARTIFACT_KINDS`): the server minted
            // an object key, signed a PUT for it, and `_terminal_outputs` holds
            // the report to `verify_result_ref(expected_key)`. Reporting
            // "succeeded" with no `result_ref` therefore failed the step with
            // "Kết quả từ máy không hợp lệ". So the steps go up as the artifact,
            // and `recording` is kept only for what the window shows.
            let outcome = form_result::upload_json(core, job, "edge.recording", &steps).await;
            let status = if outcome.error.is_some() {
                EdgeJobStatus::Failed
            } else if outcome.degrade_reason.is_some() {
                EdgeJobStatus::Degraded
            } else {
                EdgeJobStatus::Succeeded
            };
            JobReport {
                job: jobs::report(job, status, outcome, policy_version, hash),
                notice: None,
                recording: Some(steps),
            }
        }
        ExtensionOutcome::Captured { report } => {
            let outcome = match native_capture::verify(capture, &report) {
                Ok(bytes) => upload_capture(runtime, core, job, &report.filename, &bytes).await,
                Err(reason) => Outcome::failed(reason),
            };
            reported(outcome)
        }
        // Chunks arrived but the success names no capture: the page they
        // carried would be lost behind a success (R-19 — never "succeeded
        // without the page").
        ExtensionOutcome::Done { .. } if capture.is_some() => {
            reported(Outcome::failed(native_capture::CAPTURE_MISMATCH))
        }
        ExtensionOutcome::Done { download, result } => {
            // R-8: a read-back result is held to `payload.result_fields` and
            // uploaded as the artifact (`jobs::form_result::finish`).
            if let Some(outcome) = form_result::finish(core, job, result).await {
                let status = if outcome.error.is_some() {
                    EdgeJobStatus::Failed
                } else {
                    EdgeJobStatus::Succeeded
                };
                return JobReport {
                    job: jobs::report(job, status, outcome, policy_version, hash),
                    notice: None,
                    recording: None,
                };
            }
            // Nothing downloaded ⇒ nothing to upload; the step still succeeded.
            let Some(name) = download else {
                return JobReport {
                    job: jobs::report(
                        job,
                        EdgeJobStatus::Succeeded,
                        Outcome::default(),
                        policy_version,
                        hash,
                    ),
                    notice: None,
                    recording: None,
                };
            };
            reported(upload_download(runtime, core, job, &name).await)
        }
    }
}

/// A finished job's status from its outcome: failed on an error, degraded on a
/// degrade reason, else succeeded.
fn status_of(outcome: &Outcome) -> EdgeJobStatus {
    if outcome.error.is_some() {
        EdgeJobStatus::Failed
    } else if outcome.degrade_reason.is_some() {
        EdgeJobStatus::Degraded
    } else {
        EdgeJobStatus::Succeeded
    }
}

/// Verifies the file Chrome downloaded, moves it into the granted folder, and
/// PUTs it to the presigned target (AD-1).
///
/// The extension reports an absolute path because it cannot choose one (see
/// `crate::downloads`), so the path is treated as a claim and checked in three
/// steps before a byte is read:
///
/// 1. it must resolve inside the user's own download folder — the check that
///    stops a compromised extension naming `~/.ssh/id_rsa`;
/// 2. the file must measure exactly what was reported;
/// 3. the destination inside the job's `download_dir` must pass the **write**
///    grant, which is the same grant the enforcer approved before the browser
///    was told anything.
///
/// Only then is it moved and read through [`DeviceRuntime::read_granted`], so
/// the grant's per-file ceiling still applies to what gets uploaded.
async fn upload_download(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    report: &jobs::DownloadReport,
) -> Outcome {
    let dir = match download_dir(job) {
        Ok(dir) => dir,
        Err(outcome) => return outcome,
    };
    let Some(root) = crate::downloads::downloads_root() else {
        return Outcome::failed(crate::downloads::ROOT_UNKNOWN);
    };
    // (1) + (2): inside the download folder, and the size it was reported as.
    let source = match crate::downloads::accept_downloaded(&report.path, report.bytes, &root) {
        Ok(path) => path,
        Err(reason) => return Outcome::degraded(reason),
    };
    // The name comes from the resolved file, not from the reported string, so a
    // directory component can never survive into the destination.
    let Ok(name) = crate::files::safe_file_name(&source) else {
        return Outcome::failed("file:name_rejected");
    };
    // (3) The move is a write, so it goes through the write grant.
    let destination = match granted_destination(runtime, dir, &name) {
        Ok(path) => path,
        Err(outcome) => return outcome,
    };
    let target = match jobs::upload_target(job) {
        Ok(target) => target,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    if let Err(reason) = crate::downloads::move_into(&source, &destination) {
        return Outcome::failed(reason);
    }
    upload_granted(runtime, core, &target, &destination).await
}

/// Writes a verified native capture (R-18) into the job's `download_dir` and
/// uploads it — the download's path minus Chrome: the same bare-name rule as
/// the step's `filename` (`jobs::capture::is_bare_filename`), the same write
/// grant, then the same [`upload_granted`] tail. The presigned URL never
/// reaches the extension; only this host holds it.
async fn upload_capture(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    filename: &str,
    bytes: &[u8],
) -> Outcome {
    let dir = match download_dir(job) {
        Ok(dir) => dir,
        Err(outcome) => return outcome,
    };
    let name = match crate::files::safe_file_name(std::path::Path::new(filename)) {
        Ok(name) if name == filename && jobs::capture::is_bare_filename(&name) => name,
        _ => return Outcome::failed("file:name_rejected"),
    };
    let destination = match granted_destination(runtime, dir, &name) {
        Ok(path) => path,
        Err(outcome) => return outcome,
    };
    let target = match jobs::upload_target(job) {
        Ok(target) => target,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    let written = destination
        .parent()
        .map_or(Ok(()), std::fs::create_dir_all)
        .and_then(|()| std::fs::write(&destination, bytes));
    if written.is_err() {
        return Outcome::failed(native_capture::CAPTURE_WRITE_FAILED);
    }
    upload_granted(runtime, core, &target, &destination).await
}

/// `payload.download_dir` — where a download or a native capture is written.
fn download_dir(job: &EdgeJob) -> Result<&str, Outcome> {
    job.payload
        .get(jobs::payload::DOWNLOAD_DIR)
        .and_then(|v| v.as_str())
        .ok_or_else(|| Outcome::failed("payload:download_dir_missing"))
}

/// `dir/name`, resolved against the **write** grant — the same grant the
/// enforcer approved before the browser was told anything. A path outside every
/// grant degrades `grant_miss`, which a person can resolve.
fn granted_destination(
    runtime: &DeviceRuntime,
    dir: &str,
    name: &str,
) -> Result<std::path::PathBuf, Outcome> {
    let destination = std::path::Path::new(dir).join(name);
    match runtime.resolve_write(&destination) {
        Ok(path) => Ok(path),
        Err(reason) if reason == crate::enforcer::GRANT_MISS => {
            Err(Outcome::degraded(crate::enforcer::GRANT_MISS))
        }
        Err(reason) => Err(Outcome::failed(reason)),
    }
}

/// The ONE tail for a file this host put in a granted folder: read it back
/// through the grants (the grant's per-file ceiling is its promise), compute
/// the `result_ref`, PUT the bytes to the presigned target.
async fn upload_granted(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    target: &jobs::UploadTarget,
    destination: &std::path::Path,
) -> Outcome {
    let bytes = match runtime.read_granted(destination) {
        Ok(bytes) => bytes,
        Err(reason) if reason == crate::enforcer::GRANT_MISS => {
            return Outcome::degraded(crate::enforcer::GRANT_MISS);
        }
        Err(reason) => return Outcome::failed(reason),
    };
    let reference = match jobs::result_ref(target, &bytes) {
        Ok(reference) => reference,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    match core
        .put_bytes("edge.result", &target.url, bytes, &target.content_type)
        .await
    {
        Ok(()) => Outcome::success(reference),
        Err(err) => Outcome::failed(format!("upload:{}", err.code())),
    }
}

#[cfg(test)]
#[path = "browser_job_tests.rs"]
mod tests;
