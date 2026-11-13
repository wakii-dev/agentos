//! R-13 end to end inside the host: enforcer → paused replay → question →
//! answer → reference check → resume or cancel. The extension and the person
//! are played by tasks; everything between them is the real code path
//! (`runtime::execute`).
//!
//! The one property every test pins: `replay.resume` — the only instruction
//! that lets the extension run the commit step — is sent ONLY after an approval
//! whose reference verified on this machine.

use std::sync::{Arc, Mutex};

use crate::contracts::schemas::EdgeFrameApprovalResultDecision as Verdict;
use crate::contracts::{EdgeJob, EdgeJobStatus};
use crate::device::DeviceLink;
use crate::enforcer;
use crate::http::CoreClient;
use crate::keychain::{MemorySecretStore, Secret};
use crate::policy::fixtures::{far_future, pack_body, sign, signing_key};
use crate::runtime::{DeviceRuntime, JobReport, execute};
use crate::write_confirm as wc;
use crate::write_confirm::tests::{
    DEVICE_ID, confirm_block, confirm_job, reference_body, signed_reference, summary,
};
use crate::write_gate::{ApprovalAnswer, PendingAsk};

fn machine() -> DeviceRuntime {
    let runtime = DeviceRuntime::new(
        Box::new(MemorySecretStore::default()),
        Box::new(MemorySecretStore::default()),
    );
    runtime
        .adopt(DeviceLink {
            device_id: DEVICE_ID.into(),
            status: "active".into(),
            approved_caps: vec!["replay_web".into()],
            credential: Secret::new("cred"),
            credential_kid: "kid-1".into(),
            expires_at: "2026-12-31T00:00:00Z".into(),
            gateway_url: url::Url::parse("wss://agentos.test:8443/edge/connect").unwrap(),
            server_signing_key: signing_key().verifying_key(),
            owner: Some("finance.lead".into()),
        })
        .unwrap();
    // The pack the server signs today: max_level 2.
    let mut body = pack_body(1, far_future());
    body["allowlist"] = serde_json::json!({ "origins": ["https://portal.test"], "apps": [] });
    runtime.apply_policy(&sign(&body), None).expect("pack");
    runtime
}

fn core() -> CoreClient {
    CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap()).unwrap()
}

fn paused() -> serde_json::Value {
    serde_json::json!({
        "status": "paused", "steps_run": 3, "steps_skipped": 0,
        "filled": [{ "seq": 1, "value": "0101234567" }, { "seq": 2, "value": null }],
    })
}

/// Plays the extension: answers `replay.start` with `start`, `replay.resume`
/// with success, `replay.cancel` with cancelled; records every instruction.
fn extension(
    runtime: &DeviceRuntime,
    start: serde_json::Value,
) -> Arc<Mutex<Vec<serde_json::Value>>> {
    let seen = Arc::new(Mutex::new(Vec::new()));
    let bridge = runtime.bridge();
    let (tx, mut rx) = tokio::sync::mpsc::channel::<serde_json::Value>(8);
    bridge.attach(tx);
    let log = seen.clone();
    tokio::spawn(async move {
        while let Some(request) = rx.recv().await {
            log.lock().unwrap().push(request.clone());
            let body = match request["type"].as_str().unwrap() {
                "replay.start" => start.clone(),
                "replay.resume" => serde_json::json!({ "status": "success", "steps_run": 5 }),
                _ => serde_json::json!({ "status": "failed", "reason": "cancelled" }),
            };
            bridge.deliver(crate::native::ExtensionFrame {
                id: request["id"].as_str().unwrap().to_string(),
                kind: "replay.done".into(),
                body: body.as_object().unwrap().clone(),
            });
        }
    });
    seen
}

/// Runs `job` while playing the person + server: takes the job's question and
/// answers it with `answer` (`None` = nobody answers). `None` back = the job
/// finished without asking anything.
async fn run_answering(
    runtime: &DeviceRuntime,
    job: &EdgeJob,
    answer: impl FnOnce(&PendingAsk) -> Option<ApprovalAnswer>,
) -> (JobReport, Option<PendingAsk>) {
    let gate = runtime.approvals();
    let core = core();
    let run = execute(runtime, &core, job);
    tokio::pin!(run);
    let ask = tokio::select! {
        report = &mut run => return (report, None),
        ask = gate.next_ask() => ask.expect("the queue is open"),
    };
    if let Some(reply) = answer(&ask) {
        assert!(gate.deliver(&ask.job_id, reply), "the job is waiting");
    }
    (run.await, Some(ask))
}

/// Runs a job that must end WITHOUT asking anyone; bounded, so a regression
/// that does ask fails in seconds instead of waiting out the 600 s deadline.
async fn decided_alone(runtime: &DeviceRuntime, job: &EdgeJob) -> JobReport {
    tokio::time::timeout(
        std::time::Duration::from_secs(5),
        execute(runtime, &core(), job),
    )
    .await
    .expect("decided without waiting for a person")
}

fn approved(reference: Option<serde_json::Value>) -> ApprovalAnswer {
    ApprovalAnswer {
        decision: Verdict::Approved,
        decision_hash: Some(wc::sha256_canonical(&summary())),
        approval_ref: reference,
    }
}

fn instructions(seen: &Arc<Mutex<Vec<serde_json::Value>>>) -> Vec<String> {
    seen.lock()
        .unwrap()
        .iter()
        .map(|r| r["type"].as_str().unwrap().to_string())
        .collect()
}

fn job() -> EdgeJob {
    confirm_job(3, Some(confirm_block(&summary())))
}

fn reason(report: &JobReport) -> Option<&str> {
    report.job.degrade_reason.as_deref()
}

#[tokio::test]
async fn a_verified_reference_resumes_and_the_submit_runs() {
    let runtime = machine();
    let seen = extension(&runtime, paused());
    let (report, ask) = run_answering(&runtime, &job(), |_| {
        Some(approved(Some(signed_reference())))
    })
    .await;
    let ask = ask.expect("the person was asked");

    assert_eq!(
        report.job.status,
        EdgeJobStatus::Succeeded,
        "{:?}",
        report.job
    );
    assert_eq!(instructions(&seen), ["replay.start", "replay.resume"]);
    let start = seen.lock().unwrap()[0].clone();
    assert_eq!(
        start["stop_before_seq"], 3,
        "the fill stops before the submit"
    );
    assert!(
        start.get("confirm").is_none(),
        "the summary stays in the host"
    );

    assert_eq!(ask.level, 3);
    assert_eq!(ask.decision_hash, wc::sha256_canonical(&summary()));
    assert!(ask.summary.contains("Mã số thuế = 0101234567"));
    assert!(ask.notice.contains("https://portal.test"));
    assert!(!runtime.approvals().is_waiting(ask.job_id.as_str()));
}

#[tokio::test]
async fn an_approval_without_a_valid_reference_never_submits() {
    let tampered = {
        let mut r = signed_reference();
        r["summary_hash"] = serde_json::json!("f".repeat(64));
        r
    };
    let other_device = {
        let mut body = reference_body();
        body["device_id"] = serde_json::json!("dev_ffffffffffff");
        sign(&body)
    };
    let expired = {
        let mut body = reference_body();
        body["expires_at"] = serde_json::json!("2026-01-01T00:00:00Z");
        sign(&body)
    };
    let echo = ApprovalAnswer {
        decision_hash: Some("0".repeat(64)),
        ..approved(Some(signed_reference()))
    };
    for (label, answer) in [
        ("missing", approved(None)),
        ("bad signature", approved(Some(tampered))),
        ("other machine", approved(Some(other_device))),
        ("expired", approved(Some(expired))),
        ("hash echo", echo),
    ] {
        let runtime = machine();
        let seen = extension(&runtime, paused());
        let (report, _) = run_answering(&runtime, &job(), move |_| Some(answer)).await;
        assert_eq!(reason(&report), Some(wc::WRITE_REF_INVALID), "{label}");
        assert_eq!(report.job.status, EdgeJobStatus::Degraded, "{label}");
        assert_eq!(
            instructions(&seen),
            ["replay.start", "replay.cancel"],
            "{label}: the submit must never be resumed"
        );
    }
}

#[tokio::test]
async fn huy_or_a_server_expiry_stops_the_step_by_name() {
    for (decision, expected) in [
        (Verdict::Rejected, wc::WRITE_NOT_CONFIRMED),
        (Verdict::Expired, wc::WRITE_CONFIRM_TIMEOUT),
    ] {
        let runtime = machine();
        let seen = extension(&runtime, paused());
        let (report, _) = run_answering(&runtime, &job(), move |_| {
            Some(ApprovalAnswer {
                decision,
                decision_hash: None,
                // Even a valid reference does not turn a "no" into a submit.
                approval_ref: Some(signed_reference()),
            })
        })
        .await;
        assert_eq!(reason(&report), Some(expected));
        assert_eq!(instructions(&seen), ["replay.start", "replay.cancel"]);
    }
}

#[tokio::test]
async fn nobody_answering_times_out_and_cancels() {
    let runtime = machine();
    let seen = extension(&runtime, paused());
    let mut short = job();
    short.timeout_at = chrono::Utc::now() + chrono::Duration::milliseconds(300);
    let (report, ask) = run_answering(&runtime, &short, |_| None).await;
    let ask = ask.expect("the person was asked");
    assert_eq!(reason(&report), Some(wc::WRITE_CONFIRM_TIMEOUT));
    assert_eq!(instructions(&seen), ["replay.start", "replay.cancel"]);
    assert!(
        !runtime.approvals().is_waiting(&ask.job_id),
        "a timed-out waiter is withdrawn"
    );
    assert!(
        !runtime
            .approvals()
            .deliver(&ask.job_id, approved(Some(signed_reference())))
    );
}

#[tokio::test]
async fn a_fill_that_differs_from_the_summary_is_never_asked_about() {
    let runtime = machine();
    let mut wrong = paused();
    wrong["filled"][0]["value"] = serde_json::json!("0399999999");
    let seen = extension(&runtime, wrong);
    let report = decided_alone(&runtime, &job()).await;
    assert_eq!(reason(&report), Some(wc::WRITE_CONFIRM_MISMATCH));
    assert_eq!(instructions(&seen), ["replay.start", "replay.cancel"]);
    let nothing = tokio::time::timeout(
        std::time::Duration::from_millis(50),
        runtime.approvals().next_ask(),
    )
    .await;
    assert!(nothing.is_err(), "no question was raised");
}

#[tokio::test]
async fn an_extension_that_ran_past_the_pause_is_a_failure_not_a_success() {
    let runtime = machine();
    let seen = extension(&runtime, serde_json::json!({ "status": "success" }));
    let report = decided_alone(&runtime, &job()).await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(
        report.job.error.as_deref(),
        Some("write_confirm:not_paused")
    );
    assert_eq!(instructions(&seen), ["replay.start"]);
}

#[tokio::test]
async fn without_a_confirm_block_or_at_l4_nothing_reaches_the_browser() {
    for job in [
        confirm_job(3, None),
        confirm_job(4, Some(confirm_block(&summary()))),
    ] {
        let runtime = machine();
        let seen = extension(&runtime, paused());
        let report = decided_alone(&runtime, &job).await;
        assert_eq!(reason(&report), Some(enforcer::LEVEL_EXCEEDED));
        assert!(instructions(&seen).is_empty(), "denied before the browser");
    }
}

#[tokio::test]
async fn the_same_reference_handed_back_again_never_submits_twice() {
    // Review Pass 2: a redelivered job (same job id, new seq) answered with the
    // reference already acted on is refused. RED when `run` drops `consume_ref`.
    let runtime = machine();
    let seen = extension(&runtime, paused());
    let (first, _) = run_answering(&runtime, &job(), |_| {
        Some(approved(Some(signed_reference())))
    })
    .await;
    assert_eq!(first.job.status, EdgeJobStatus::Succeeded);
    let (again, _) = run_answering(&runtime, &job(), |_| {
        Some(approved(Some(signed_reference())))
    })
    .await;
    assert_eq!(reason(&again), Some(wc::WRITE_REF_INVALID));
    assert_eq!(
        instructions(&seen),
        [
            "replay.start",
            "replay.resume",
            "replay.start",
            "replay.cancel"
        ]
    );
}

#[tokio::test]
async fn a_confirmed_submit_reads_its_page_through_downloads_not_chunks() {
    // RED when the start keeps `capture: "native"`: a paused replay finishes
    // under `replay.resume`, so chunks sent on the start's id would never meet
    // the `replay.done.capture` that names them (every such job would fail
    // `capture_mismatch`).
    let mut job = job();
    job.payload["steps"]
        .as_array_mut()
        .unwrap()
        .push(serde_json::json!({ "seq": 4, "action": "capture_page" }));
    assert!(
        crate::jobs::native_capture::reads_page(&job),
        "the fixture reads a page"
    );
    let runtime = machine();
    let seen = extension(&runtime, paused());
    let _ = run_answering(&runtime, &job, |_| Some(approved(None))).await;
    let start = seen.lock().unwrap()[0].clone();
    assert_eq!(start["type"], "replay.start");
    assert!(
        start
            .get(crate::jobs::native_capture::CAPTURE_KEY)
            .is_none(),
        "{start}"
    );
}
