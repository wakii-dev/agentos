//! The new kinds end to end through `runtime::execute` (decide, then act):
//! the profile each job runs in, `replay_test` never submitting,
//! `session_probe`, `open_login` (spec teach-recorded-workflow-e2e R-6, R-8,
//! R-13, R-20).

use std::sync::{Arc, Mutex};
use std::time::Duration;

use super::*;
use crate::chrome::Launch;
use crate::device::DeviceLink;
use crate::keychain::{MemorySecretStore, Secret};
use crate::native::ExtensionFrame;
use crate::policy::fixtures::{far_future, pack_body, sign, signing_key};
use crate::profiles::tests::KEY;

type Seen = Arc<Mutex<Vec<serde_json::Value>>>;

fn core() -> CoreClient {
    CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap()).unwrap()
}

/// A linked machine, pack: `https://portal.test` allowed, max_level 2, and a
/// profiles root of its own. No real Chrome is ever started: the launcher is a
/// recorder that may "connect" the profile it was asked to start.
fn machine(label: &str) -> (DeviceRuntime, Arc<Mutex<Vec<Launch>>>) {
    let runtime = DeviceRuntime::new(
        Box::new(MemorySecretStore::default()),
        Box::new(MemorySecretStore::default()),
    );
    runtime
        .adopt(DeviceLink {
            device_id: "dev_7c4ab9e1".into(),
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
    let mut body = pack_body(1, far_future());
    body["allowlist"] = serde_json::json!({ "origins": ["https://portal.test"], "apps": [] });
    runtime.apply_policy(&sign(&body), None).expect("pack");
    let root = std::env::temp_dir().join(format!("cowork-jobkinds-{label}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    runtime.profile_host().set_root(root, &runtime.bridge());
    let launches = Arc::new(Mutex::new(Vec::new()));
    let log = launches.clone();
    runtime.profile_host().set_launcher(
        Arc::new(move |launch| {
            log.lock().unwrap().push(launch);
            Ok(())
        }),
        Duration::from_millis(100),
    );
    (runtime, launches)
}

/// Plays the extension of ONE profile: answers each instruction with
/// `answer(type)`, records what it was sent.
fn extension(
    runtime: &DeviceRuntime,
    slot: ProfileSlot,
    answer: impl Fn(&str) -> serde_json::Value + Send + 'static,
) -> Seen {
    let seen: Seen = Arc::default();
    let bridge = runtime.bridge();
    let (tx, mut rx) = tokio::sync::mpsc::channel::<serde_json::Value>(8);
    bridge.attach_in(slot.clone(), tx);
    let log = seen.clone();
    tokio::spawn(async move {
        while let Some(request) = rx.recv().await {
            log.lock().unwrap().push(request.clone());
            let kind = request["type"].as_str().unwrap().to_string();
            let done = if kind == "probe.start" {
                "probe.done"
            } else {
                "replay.done"
            };
            bridge.deliver_from(
                &slot,
                ExtensionFrame {
                    id: request["id"].as_str().unwrap().to_string(),
                    kind: done.into(),
                    body: answer(&kind).as_object().unwrap().clone(),
                },
            );
        }
    });
    seen
}

fn isolated() -> ProfileSlot {
    ProfileSlot::Isolated(KEY.into())
}

fn job(kind: &str, payload: serde_json::Value, profile: serde_json::Value) -> EdgeJob {
    let mut value = serde_json::json!({
        "job_id": "ej_9f1c2d3e4a5b", "run_id": "etr_0123456789abcdef", "step_id": "fetch_0",
        "kind": kind, "payload": payload, "status": "queued",
        "timeout_at": "2026-12-31T00:00:00Z",
    });
    if !profile.is_null() {
        value["profile"] = profile;
    }
    serde_json::from_value(value).expect("contract job")
}

fn row_profile() -> serde_json::Value {
    serde_json::json!({ "mode": "isolated", "key": KEY, "label": "Đà Nẵng" })
}

fn steps() -> serde_json::Value {
    serde_json::json!([
        { "seq": 1, "action": "read_text", "result_field": "tk", "selectors": [{ "strategy": "css", "value": "#tk" }] },
        { "seq": 2, "action": "click", "submits": true, "selectors": [{ "strategy": "css", "value": "#gui" }] },
    ])
}

fn test_payload(extra: serde_json::Value) -> serde_json::Value {
    let mut payload = serde_json::json!({
        "level": 1, "origin": "https://portal.test", "steps": steps(), "stop_before_seq": 2,
        "account_checks": [{ "key": "mst", "step_seq": 1, "expected": "0101234567" }],
    });
    for (k, v) in extra.as_object().unwrap() {
        payload[k] = v.clone();
    }
    payload
}

fn types(seen: &Seen) -> Vec<String> {
    seen.lock()
        .unwrap()
        .iter()
        .map(|r| r["type"].as_str().unwrap().to_string())
        .collect()
}

#[tokio::test]
async fn a_test_replay_runs_in_its_row_profile_and_stops_at_the_commit_point() {
    let (runtime, _) = machine("test-ok");
    let mine = extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "success", "steps_run": 1, "steps_skipped": 0, "stopped_before_seq": 2 }),
    );
    let theirs = extension(
        &runtime,
        ProfileSlot::Default,
        |_| serde_json::json!({ "status": "success" }),
    );
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "replay_test",
            test_payload(serde_json::json!({})),
            row_profile(),
        ),
    )
    .await;
    assert_eq!(
        report.job.status,
        EdgeJobStatus::Succeeded,
        "{:?}",
        report.job.error
    );
    let sent = mine.lock().unwrap()[0].clone();
    assert_eq!(sent["type"], "replay.start");
    assert_eq!(sent["test_mode"], true);
    assert_eq!(sent["stop_before_seq"], 2);
    assert_eq!(
        sent["checks"],
        serde_json::json!([{ "step_seq": 1, "key": "mst", "op": "equals", "expected": "0101234567" }]),
        "R-8: the row's account check reaches the extension"
    );
    assert!(sent.get("account_checks").is_none() && sent.get("upload").is_none());
    // RED when the slot is ignored: the person's own Chrome would run the row.
    assert!(types(&theirs).is_empty());
    assert_eq!(types(&mine), ["replay.start"], "never a resume");
}

#[tokio::test]
async fn a_confirm_block_never_puts_a_test_on_the_approval_path() {
    // RED when `job_kinds::job_request` stops clearing `write_confirm`: level 3
    // at max_level 2 would be lifted to Confirm and the submit asked for.
    let (runtime, _) = machine("test-confirm");
    let seen = extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "success" }),
    );
    let payload = test_payload(serde_json::json!({
        "level": 3,
        "confirm": crate::write_confirm::tests::confirm_block(&crate::write_confirm::tests::summary()),
    }));
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job("replay_test", payload, row_profile()),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(enforcer::LEVEL_EXCEEDED)
    );
    assert!(types(&seen).is_empty());
    assert!(
        !runtime.approvals().is_waiting("ej_9f1c2d3e4a5b"),
        "nobody was asked"
    );
}

#[tokio::test]
async fn a_test_without_a_stated_stop_point_is_not_run() {
    let (runtime, _) = machine("test-nocp");
    let seen = extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "success" }),
    );
    let mut payload = test_payload(serde_json::json!({}));
    payload.as_object_mut().unwrap().remove("stop_before_seq");
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job("replay_test", payload, row_profile()),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(
        report.job.error.as_deref(),
        Some("payload:stop_before_seq_missing")
    );
    assert!(types(&seen).is_empty());
}

#[tokio::test]
async fn a_test_that_ran_past_its_stop_fails() {
    let (runtime, _) = machine("test-past");
    extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "success", "steps_run": 2 }),
    );
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "replay_test",
            test_payload(serde_json::json!({})),
            row_profile(),
        ),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(
        report.job.error.as_deref(),
        Some("test_replay:commit_point_not_reached")
    );
}

#[tokio::test]
async fn a_failed_step_is_named_and_its_screenshot_uploaded() {
    let (runtime, _) = machine("test-shot");
    let (port, store) = fake_object_store().await;
    let jpeg = base64::Engine::encode(
        &base64::engine::general_purpose::STANDARD,
        [0xFF, 0xD8, 0xFF, 9],
    );
    extension(&runtime, isolated(), move |_| {
        serde_json::json!({
            "status": "failed", "reason": "step_7_element_not_found", "failed_step_seq": 7,
            "screenshot": { "format": "jpeg", "data": jpeg },
        })
    });
    let payload = test_payload(serde_json::json!({
        "screenshot_upload": {
            "url": format!("http://127.0.0.1:{port}/b/shot.jpg?X-Amz-Signature=abc"),
            "object_key": "tests/etr_1/shot.jpg",
            "headers": { "Content-Type": "image/jpeg" },
        },
    }));
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job("replay_test", payload, row_profile()),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(
        report.job.error.as_deref(),
        Some("step_failed:7:step_7_element_not_found")
    );
    let (head, bytes) = store.await.unwrap().expect("the screenshot was PUT");
    assert!(head.contains("content-type: image/jpeg"), "{head}");
    assert_eq!(bytes, [0xFF, 0xD8, 0xFF, 9]);
}

#[tokio::test]
async fn a_failure_with_free_text_and_no_step_is_stored_as_a_fixed_code() {
    // TD-1157: RED when a test failure without `failed_step_seq` falls through to
    // the generic replay path, which stored the extension's raw text as `error`.
    let (runtime, _) = machine("test-unparseable");
    extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "failed", "reason": "Không thấy nút Tải về" }),
    );
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "replay_test",
            test_payload(serde_json::json!({})),
            row_profile(),
        ),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(
        report.job.error.as_deref(),
        Some("step_failed:reason_unparseable")
    );
}

#[tokio::test]
async fn the_wrong_account_stops_with_the_step_and_key_and_no_file() {
    // S1-D §1a/§1d: a test ends `failed`; a real (map) replay `degraded
    // account_mismatch`, a hard denial server-side. Never a file either way.
    let (runtime, _) = machine("mismatch");
    extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "account_mismatch", "step_seq": 1, "key": "mst" }),
    );
    let run = |kind: &'static str| {
        let job = job(kind, test_payload(serde_json::json!({})), row_profile());
        let runtime = &runtime;
        async move { crate::runtime::execute(runtime, &core(), &job).await }
    };
    let test = run("replay_test").await;
    assert_eq!(test.job.status, EdgeJobStatus::Failed);
    assert_eq!(test.job.error.as_deref(), Some("account_mismatch:1:mst"));
    let real = run("replay_web").await;
    assert_eq!(real.job.status, EdgeJobStatus::Degraded);
    assert_eq!(real.job.degrade_reason.as_deref(), Some("account_mismatch"));
    assert_eq!(real.job.error.as_deref(), Some("account_mismatch:1:mst"));
    assert!(test.job.result_ref.is_none() && real.job.result_ref.is_none());
}

#[tokio::test]
async fn every_test_leaves_its_step_report_in_the_object_store() {
    let (runtime, _) = machine("report");
    let (port, store) = fake_object_store().await;
    extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "success", "steps_run": 1, "steps_skipped": 0, "stopped_before_seq": 2 }),
    );
    let payload = test_payload(serde_json::json!({
        "report_upload": {
            "url": format!("http://127.0.0.1:{port}/b/replay-report.json?X-Amz-Signature=abc"),
            "object_key": "edge/t/etr/fetch_0/replay-report.json",
            "headers": { "Content-Type": "application/json" },
        },
    }));
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job("replay_test", payload, row_profile()),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Succeeded);
    let (head, bytes) = store.await.unwrap().expect("the report was PUT");
    assert!(head.contains("content-type: application/json"), "{head}");
    let uploaded: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(uploaded["steps"][0]["status"], "ok");
    assert_eq!(
        uploaded["steps"][1]["status"], "skipped",
        "the submit never ran"
    );
    assert_eq!(uploaded["stopped_before_seq"], 2);
}

#[tokio::test]
async fn a_browser_job_naming_no_profile_fails_before_the_browser_is_asked() {
    let (runtime, launches) = machine("missing");
    let seen = extension(
        &runtime,
        ProfileSlot::Default,
        |_| serde_json::json!({ "status": "success" }),
    );
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "replay_web",
            test_payload(serde_json::json!({})),
            serde_json::Value::Null,
        ),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(profiles::PROFILE_MISSING)
    );
    assert!(types(&seen).is_empty() && launches.lock().unwrap().is_empty());
}

#[tokio::test]
async fn an_isolated_profile_without_the_extension_is_unavailable_never_the_default() {
    // RED when ensure_connected falls back to the default connection: the row
    // would download under whoever is signed in in the person's own Chrome.
    let (runtime, launches) = machine("unavailable");
    let theirs = extension(
        &runtime,
        ProfileSlot::Default,
        |_| serde_json::json!({ "status": "success" }),
    );
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "replay_web",
            test_payload(serde_json::json!({})),
            row_profile(),
        ),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(profiles::PROFILE_UNAVAILABLE)
    );
    assert!(types(&theirs).is_empty());
    let launched = launches.lock().unwrap().clone();
    let store = runtime.profile_host().store().unwrap();
    assert_eq!(
        launched.len(),
        1,
        "Cowork started that profile's Chrome once"
    );
    assert_eq!(
        launched[0].user_data_dir.as_deref(),
        Some(store.root().join(KEY).as_path())
    );
    assert!(store.root().join(KEY).is_dir());
}

#[tokio::test]
async fn an_isolated_profile_whose_extension_registers_after_launch_runs() {
    let (runtime, _) = machine("late");
    let bridge = runtime.bridge();
    let late: Seen = Arc::default();
    let slot_log = late.clone();
    // The "Chrome" started for the profile connects its extension.
    let rt_bridge = bridge.clone();
    runtime.profile_host().set_launcher(
        Arc::new(move |_launch| {
            let (tx, mut rx) = tokio::sync::mpsc::channel::<serde_json::Value>(4);
            rt_bridge.attach_in(isolated(), tx);
            let bridge = rt_bridge.clone();
            let log = slot_log.clone();
            tokio::spawn(async move {
                while let Some(request) = rx.recv().await {
                    log.lock().unwrap().push(request.clone());
                    bridge.deliver_from(
                        &isolated(),
                        ExtensionFrame {
                            id: request["id"].as_str().unwrap().to_string(),
                            kind: "probe.done".into(),
                            body: serde_json::json!({ "status": "ok" })
                                .as_object()
                                .unwrap()
                                .clone(),
                        },
                    );
                }
            });
            Ok(())
        }),
        Duration::from_secs(2),
    );
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "session_probe",
            serde_json::json!({ "level": 0, "origin": "https://portal.test" }),
            row_profile(),
        ),
    )
    .await;
    assert_eq!(
        report.job.status,
        EdgeJobStatus::Succeeded,
        "{:?}",
        report.job
    );
    assert_eq!(late.lock().unwrap()[0]["url"], "https://portal.test/");
}

#[tokio::test]
async fn a_probe_reports_ok_or_login_required_and_stays_read_only() {
    let (runtime, _) = machine("probe");
    extension(
        &runtime,
        ProfileSlot::Default,
        |_| serde_json::json!({ "status": "login_required", "system": "Cổng" }),
    );
    let probe = |level: u64, extra: serde_json::Value| {
        let mut payload = serde_json::json!({ "level": level, "origin": "https://portal.test" });
        for (k, v) in extra.as_object().unwrap() {
            payload[k] = v.clone();
        }
        job(
            "session_probe",
            payload,
            serde_json::json!({ "mode": "default" }),
        )
    };
    let report = crate::runtime::execute(&runtime, &core(), &probe(0, serde_json::json!({}))).await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(jobs::LOGIN_REQUIRED)
    );
    assert!(report.notice.is_none(), "the server notifies, once");

    let report = crate::runtime::execute(&runtime, &core(), &probe(1, serde_json::json!({}))).await;
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(enforcer::LEVEL_EXCEEDED),
        "L0 only"
    );
    // A file path on a read-only kind: refused (here already by the grants;
    // the kind's own rule holds even inside a granted folder).
    let with_path = probe(0, serde_json::json!({ "path": "a.csv" }));
    let report = crate::runtime::execute(&runtime, &core(), &with_path).await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(kind_refusal(&with_path), Some(READ_ONLY_PAYLOAD));
}

#[tokio::test]
async fn open_login_opens_the_rows_profile_with_its_label_and_needs_no_extension() {
    let (runtime, launches) = machine("login");
    let payload = serde_json::json!({
        "level": 0, "origin": "https://portal.test", "url": "https://portal.test/dang-nhap?x=1",
    });
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job("open_login", payload.clone(), row_profile()),
    )
    .await;
    assert_eq!(
        report.job.status,
        EdgeJobStatus::Succeeded,
        "{:?}",
        report.job.error
    );
    assert_eq!(report.notice.as_deref(), Some("Đăng nhập cho: Đà Nẵng"));
    let launched = launches.lock().unwrap().clone();
    let dir = runtime.profile_host().store().unwrap().root().join(KEY);
    assert_eq!(launched[0].user_data_dir.as_deref(), Some(dir.as_path()));
    assert_eq!(
        launched[0].url.as_deref(),
        Some("https://portal.test/dang-nhap?x=1")
    );

    // The default profile: the person's normal Chrome, no directory.
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job(
            "open_login",
            payload,
            serde_json::json!({ "mode": "default" }),
        ),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Succeeded);
    assert_eq!(launches.lock().unwrap()[1].user_data_dir, None);
}

#[test]
fn a_login_page_off_the_allowlisted_origin_is_refused() {
    let at = |start: &str| {
        login_kind_url(&job(
            "open_login",
            serde_json::json!({ "origin": "https://portal.test", "url": start }),
            serde_json::json!({ "mode": "default" }),
        ))
    };
    assert_eq!(
        at("https://evil.test/login"),
        Err("payload:start_url_origin")
    );
    assert_eq!(at("javascript:alert(1)"), Err("payload:start_url_origin"));
    assert_eq!(
        at("http://portal.test/login"),
        Err("payload:start_url_origin")
    );
    assert!(at("https://portal.test/login").is_ok());
}

#[test]
fn every_new_kind_is_supported_and_never_submits() {
    for kind in [
        EdgeJobKind::ReplayTest,
        EdgeJobKind::SessionProbe,
        EdgeJobKind::OpenLogin,
    ] {
        assert!(is_supported(&kind));
        assert!(never_submits(kind));
    }
    assert!(!never_submits(EdgeJobKind::ReplayWeb));
    let failed = serde_json::json!({ "status": "failed", "reason": "Some page text" });
    assert_eq!(
        read_probe_done(failed.as_object().unwrap())
            .error
            .as_deref(),
        Some("probe:unknown")
    );
    let odd = serde_json::json!({ "status": "maybe" });
    assert!(
        read_probe_done(odd.as_object().unwrap()).error.is_some(),
        "never read as ok"
    );
}

/// One PUT, answered 200; yields `(lower-cased head, body)`. Shared with
/// `browser_job_tests.rs`.
pub(crate) async fn fake_object_store() -> (u16, tokio::task::JoinHandle<Option<(String, Vec<u8>)>>)
{
    use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let handle = tokio::spawn(async move {
        let (mut stream, _) = tokio::time::timeout(Duration::from_secs(2), listener.accept())
            .await
            .ok()?
            .ok()?;
        let mut raw = Vec::new();
        let mut chunk = [0u8; 4096];
        loop {
            let n = stream.read(&mut chunk).await.ok()?;
            raw.extend_from_slice(&chunk[..n]);
            let Some(end) = raw
                .windows(4)
                .position(|w| w == b"\r\n\r\n")
                .map(|at| at + 4)
            else {
                if n == 0 {
                    return None;
                }
                continue;
            };
            let head = String::from_utf8_lossy(&raw[..end]).to_ascii_lowercase();
            let length: usize = head
                .lines()
                .find_map(|l| l.strip_prefix("content-length:"))
                .and_then(|v| v.trim().parse().ok())
                .unwrap_or(0);
            if raw.len() >= end + length || n == 0 {
                let _ = stream
                    .write_all(b"HTTP/1.1 200 OK\r\ncontent-length: 0\r\nconnection: close\r\n\r\n")
                    .await;
                return Some((head, raw[end..end + length.min(raw.len() - end)].to_vec()));
            }
        }
    });
    (port, handle)
}

#[tokio::test]
async fn the_new_kinds_are_held_to_the_origin_allowlist() {
    // RED when the enforcer's browser arm forgets a kind: a probe or a login page
    // could be opened on any site the server named.
    let (runtime, launches) = machine("allowlist");
    for kind in ["replay_test", "session_probe", "open_login"] {
        let payload = serde_json::json!({ "level": 0, "origin": "https://evil.example", "stop_before_seq": null });
        let report = crate::runtime::execute(
            &runtime,
            &core(),
            &job(kind, payload, serde_json::json!({ "mode": "default" })),
        )
        .await;
        assert_eq!(
            report.job.degrade_reason.as_deref(),
            Some(enforcer::ALLOWLIST_MISS),
            "{kind}"
        );
    }
    assert!(launches.lock().unwrap().is_empty());
}

#[test]
fn the_account_check_op_travels_and_an_unknown_one_is_refused() {
    // RED when `extension_body` hardcodes `equals` (S1-I): a schema `contains`
    // check (the badge holds more than the value) would always be a mismatch.
    let with = |op: Option<&str>| {
        let mut payload = test_payload(serde_json::json!({}));
        if let Some(op) = op {
            payload["account_checks"][0]["op"] = serde_json::json!(op);
        }
        extension_body(&job("replay_test", payload, row_profile()))
    };
    assert_eq!(
        with(Some("contains")).unwrap()["checks"][0]["op"],
        "contains"
    );
    assert_eq!(with(None).unwrap()["checks"][0]["op"], "equals");
    assert_eq!(with(Some("fuzzy")).unwrap_err(), "payload:account_checks");
}

fn report_upload(port: u16) -> serde_json::Value {
    serde_json::json!({
        "url": format!("http://127.0.0.1:{port}/b/replay-report.json?X-Amz-Signature=abc"),
        "object_key": "edge/t/etr/fetch_0/replay-report.json",
        "headers": { "Content-Type": "application/json" },
    })
}

#[tokio::test]
async fn an_account_check_past_the_stop_is_refused_not_skipped() {
    // RED when the check is left to the extension (review CW-4): it stops before
    // seq 2, never checks the account, and the test passes.
    let (runtime, _) = machine("check-past-stop");
    let (port, store) = fake_object_store().await;
    let seen = extension(
        &runtime,
        isolated(),
        |_| serde_json::json!({ "status": "success", "stopped_before_seq": 2 }),
    );
    let payload = test_payload(serde_json::json!({
        "account_checks": [{ "key": "mst", "step_seq": 2, "expected": "0101234567" }],
        "report_upload": report_upload(port),
    }));
    let report = crate::runtime::execute(
        &runtime,
        &core(),
        &job("replay_test", payload, row_profile()),
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(
        report.job.error.as_deref(),
        Some("account_check_unreachable:2")
    );
    assert!(types(&seen).is_empty(), "the browser is never told");
    let (_, bytes) = store.await.unwrap().expect("the report was PUT");
    let uploaded: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(uploaded["fail_reason"], "account_check_unreachable:2");
}

#[tokio::test]
async fn a_test_the_host_refuses_for_its_level_still_leaves_its_report() {
    // RED when `kind_refusal` returns before the report (review CW-7).
    let (runtime, _) = machine("refused-level");
    let (port, store) = fake_object_store().await;
    let payload =
        test_payload(serde_json::json!({ "level": 3, "report_upload": report_upload(port) }));
    // Past the enforcer (its own ceiling is tested elsewhere): the host's per-kind one.
    let report = run_allowed(
        &runtime,
        &core(),
        &job("replay_test", payload, row_profile()),
        crate::enforcer::Decision::Allow,
        None,
        None,
    )
    .await;
    assert_ne!(report.job.status, EdgeJobStatus::Succeeded);
    let (_, bytes) = store.await.unwrap().expect("the report was PUT");
    let uploaded: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    assert!(uploaded["fail_reason"].is_string(), "{uploaded}");
}
