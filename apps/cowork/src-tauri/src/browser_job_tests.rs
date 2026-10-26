//! A page read natively (spec cowork-sheet-row-enrich R-18, R-19, H12) end to
//! end through `runtime::execute`: the flag on `replay.start`, the chunks, the
//! verify, the write into the granted folder and the ONE upload tail — and the
//! download path, which must keep working beside it.

use base64::Engine as _;

use super::*;
use crate::device::DeviceLink;
use crate::job_kinds::tests::fake_object_store;
use crate::jobs::native_capture::{
    self as nc, Assembly, CAPTURE_AND_OTHER, CAPTURE_CHUNK_INVALID, CAPTURE_MISMATCH,
};
use crate::keychain::{MemorySecretStore, Secret};
use crate::native::ExtensionFrame;
use crate::policy::fixtures::{far_future, pack_body, sign, signing_key};

fn core() -> CoreClient {
    CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap()).unwrap()
}

/// A linked machine whose pack allows `https://posts.example.test` and grants
/// `granted` read-write, with writes into a grant allowed (`file.write`).
fn machine(granted: &std::path::Path) -> DeviceRuntime {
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
    body["grants"] = serde_json::json!([{
        "id": "grn_464a97745a30", "mode": "read_write", "root": granted.to_string_lossy(),
    }]);
    body["allowlist"] =
        serde_json::json!({ "origins": ["https://posts.example.test"], "apps": [] });
    body["approval"] = serde_json::json!({
        "write_effects": "grant", "allow_vision_fallback": false, "overlay_timeout_s": 120,
    });
    runtime.apply_policy(&sign(&body), None).expect("pack");
    runtime
}

fn folder(label: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!("cowork-capture-{label}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).expect("granted folder");
    dir.canonicalize().expect("canonical")
}

/// The job the server dispatches for one sheet row: navigate + `capture_page`.
fn page_job(port: u16, dir: &std::path::Path) -> EdgeJob {
    serde_json::from_value(serde_json::json!({
        "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_1", "step_id": "doc_trang",
        "kind": "replay_web", "profile": { "mode": "default" },
        "payload": {
            "level": 1,
            "origin": "https://posts.example.test",
            "steps": [
                { "seq": 0, "action": "navigate", "url": "https://posts.example.test/p/1" },
                { "seq": 1, "action": "capture_page", "filename": "trang-1.html" },
            ],
            "download_dir": dir.to_string_lossy(),
            "upload": {
                "url": format!("http://127.0.0.1:{port}/b/trang-1.html?X-Amz-Signature=abc"),
                "object_key": "edge/fptshop/run_1/doc_trang/trang-1.html",
                "headers": { "Content-Type": "text/html" },
            },
        },
        "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
    }))
    .unwrap()
}

fn b64(bytes: &[u8]) -> String {
    base64::engine::general_purpose::STANDARD.encode(bytes)
}

fn capture_of(page: &[u8], chunks: u64) -> serde_json::Value {
    serde_json::json!({
        "filename": "trang-1.html", "bytes": page.len(), "sha256": crate::jobs::sha256_hex(page),
        "chunks": chunks,
    })
}

/// Plays the extension: on `replay.start`, posts `chunks` (bodies) under the
/// request's id, then `done`. Hands back the `replay.start` it was sent.
fn extension(
    runtime: &DeviceRuntime,
    chunks: Vec<serde_json::Value>,
    done: serde_json::Value,
) -> tokio::task::JoinHandle<serde_json::Value> {
    let bridge = runtime.bridge();
    let (tx, mut rx) = tokio::sync::mpsc::channel::<serde_json::Value>(4);
    bridge.attach(tx);
    tokio::spawn(async move {
        let request = rx.recv().await.expect("replay.start");
        let id = request["id"].as_str().unwrap().to_string();
        let frame = |kind: &str, body: &serde_json::Value| ExtensionFrame {
            id: id.clone(),
            kind: kind.into(),
            body: body.as_object().unwrap().clone(),
        };
        for chunk in &chunks {
            bridge.deliver(frame(nc::CHUNK_TYPE, chunk));
        }
        bridge.deliver(frame("replay.done", &done));
        request
    })
}

const PAGE: &str =
    "<!--cowork:captured-url https://posts.example.test/p/1 -->\n<html>12 bình luận</html>";

#[tokio::test]
async fn a_page_read_natively_is_written_into_the_granted_folder_then_uploaded() {
    // RED when the flag stops reaching `replay.start` (the extension falls back
    // to Chrome Downloads: a bubble and a file in Downloads for every row), when
    // the chunks are not reassembled, or when the page leaves by a second upload
    // path instead of `read_granted → put_bytes → result_ref`.
    let dir = folder("ok");
    let runtime = machine(&dir);
    let (port, store) = fake_object_store().await;
    let page = PAGE.as_bytes();
    let (a, b) = page.split_at(25);
    let sent = extension(
        &runtime,
        vec![
            serde_json::json!({ "index": 0, "total": 2, "data": b64(a) }),
            serde_json::json!({ "index": 1, "total": 2, "data": b64(b) }),
        ],
        serde_json::json!({ "status": "success", "steps_run": 2, "capture": capture_of(page, 2) }),
    );
    let report = crate::runtime::execute(&runtime, &core(), &page_job(port, &dir)).await;

    assert_eq!(
        report.job.status,
        EdgeJobStatus::Succeeded,
        "{:?}",
        report.job.error
    );
    let request = sent.await.unwrap();
    assert_eq!(request[nc::CAPTURE_KEY], nc::NATIVE_CAPTURE);
    assert!(
        request.get("upload").is_none(),
        "no presigned URL in the extension"
    );
    assert!(request.get("download_dir").is_none());
    assert_eq!(std::fs::read(dir.join("trang-1.html")).unwrap(), page);
    let (head, body) = store.await.unwrap().expect("the page was PUT");
    assert!(
        head.starts_with("put /b/trang-1.html?x-amz-signature=abc"),
        "{head}"
    );
    assert!(head.contains("content-type: text/html"), "{head}");
    assert_eq!(body, page);
    let reference = report.job.result_ref.expect("result_ref");
    assert_eq!(*reference.sha256, crate::jobs::sha256_hex(page));
    assert_eq!(reference.bytes, page.len() as u64);
    assert_eq!(runtime.bridge().orphan_replies(), 0);
    let _ = std::fs::remove_dir_all(&dir);
}

#[tokio::test]
async fn a_broken_chunk_or_a_report_that_lies_fails_the_job_and_uploads_nothing() {
    let page = PAGE.as_bytes();
    let mut lying = capture_of(page, 1);
    lying["sha256"] = serde_json::json!(crate::jobs::sha256_hex(b"another page"));
    let good = serde_json::json!({ "index": 0, "total": 1, "data": b64(page) });
    for (label, chunks, capture, reason) in [
        // RED when the order check goes.
        (
            "order",
            vec![serde_json::json!({ "index": 1, "total": 1, "data": b64(page) })],
            capture_of(page, 1),
            CAPTURE_CHUNK_INVALID,
        ),
        (
            "base64",
            vec![serde_json::json!({ "index": 0, "total": 1, "data": "%%%" })],
            capture_of(page, 1),
            CAPTURE_CHUNK_INVALID,
        ),
        ("sha", vec![good.clone()], lying, CAPTURE_MISMATCH),
        (
            "count",
            vec![good.clone()],
            capture_of(page, 2),
            CAPTURE_MISMATCH,
        ),
        // A capture no chunk carried: never a success without the page (R-19).
        ("none", vec![], capture_of(page, 1), CAPTURE_MISMATCH),
    ] {
        let dir = folder(label);
        let runtime = machine(&dir);
        let (port, store) = fake_object_store().await;
        let _sent = extension(
            &runtime,
            chunks,
            serde_json::json!({ "status": "success", "capture": capture }),
        );
        let report = crate::runtime::execute(&runtime, &core(), &page_job(port, &dir)).await;
        assert_eq!(report.job.status, EdgeJobStatus::Failed, "{label}");
        assert_eq!(report.job.error.as_deref(), Some(reason), "{label}");
        assert!(report.job.result_ref.is_none(), "{label}");
        assert!(
            store.await.unwrap().is_none(),
            "{label}: nothing may be uploaded"
        );
        assert!(
            !dir.join("trang-1.html").exists(),
            "{label}: nothing may be written"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }
}

#[tokio::test]
async fn a_page_that_never_opened_reaches_the_server_as_page_unreachable_unchanged() {
    // R-20: the extension refuses the browser's network error page as
    // `step_<seq>_page_unreachable`. RED when the host rewrites, collapses
    // (`reason_unparseable`) or drops that code — the server would then read
    // the row as "no data (blocked or sign-in)" instead of "could not open".
    let dir = folder("unreachable");
    let runtime = machine(&dir);
    let (port, store) = fake_object_store().await;
    let _sent = extension(
        &runtime,
        vec![],
        serde_json::json!({
            "status": "failed", "reason": "step_1_page_unreachable", "failed_step_seq": 1,
        }),
    );
    let report = crate::runtime::execute(&runtime, &core(), &page_job(port, &dir)).await;
    assert_eq!(report.job.status, EdgeJobStatus::Failed);
    assert_eq!(report.job.error.as_deref(), Some("step_1_page_unreachable"));
    assert!(report.job.result_ref.is_none());
    assert!(store.await.unwrap().is_none(), "nothing may be uploaded");
    assert!(!dir.join("trang-1.html").exists());
    let _ = std::fs::remove_dir_all(&dir);
}

#[tokio::test]
async fn chunks_without_a_capture_report_or_a_capture_beside_a_download_are_refused() {
    let page = PAGE.as_bytes();
    let good = serde_json::json!({ "index": 0, "total": 1, "data": b64(page) });
    let download = serde_json::json!({ "id": 1, "path": "/Users/an/Downloads/p.html", "bytes": 1 });
    for (label, chunks, done, reason) in [
        // RED when the extra chunks are dropped behind a plain success.
        (
            "unreported",
            vec![good.clone()],
            serde_json::json!({ "status": "success" }),
            CAPTURE_MISMATCH,
        ),
        // One artifact per job (H12 §4) — RED when either half wins silently.
        (
            "both",
            vec![good.clone()],
            serde_json::json!({
                "status": "success", "capture": capture_of(page, 1), "download": download,
            }),
            CAPTURE_AND_OTHER,
        ),
        (
            "result",
            vec![good.clone()],
            serde_json::json!({
                "status": "success", "capture": capture_of(page, 1), "result": { "so": "1" },
            }),
            CAPTURE_AND_OTHER,
        ),
    ] {
        let dir = folder(label);
        let runtime = machine(&dir);
        let (port, store) = fake_object_store().await;
        let _sent = extension(&runtime, chunks, done);
        let report = crate::runtime::execute(&runtime, &core(), &page_job(port, &dir)).await;
        assert_eq!(report.job.error.as_deref(), Some(reason), "{label}");
        assert!(store.await.unwrap().is_none(), "{label}");
        let _ = std::fs::remove_dir_all(&dir);
    }
}

fn assembled(page: &[u8]) -> Option<Assembly> {
    let mut assembly = Assembly::default();
    let chunk = serde_json::json!({ "index": 0, "total": 1, "data": b64(page) });
    assembly.push(chunk.as_object().unwrap()).unwrap();
    Some(assembly)
}

fn done_with(capture: serde_json::Value) -> serde_json::Map<String, serde_json::Value> {
    serde_json::json!({ "status": "success", "capture": capture })
        .as_object()
        .unwrap()
        .clone()
}

#[tokio::test]
async fn a_capture_is_written_only_through_the_write_grant_and_as_a_bare_name() {
    // The enforcer refuses a `download_dir` outside every grant before the
    // browser is asked (same as a download); this pins the write itself, so a
    // capture can never land where the grant does not reach. RED when
    // `upload_capture` writes without `resolve_write`.
    let page = PAGE.as_bytes();
    let granted = folder("grant");
    let outside = folder("outside");
    let runtime = machine(&granted);
    let report = finish(
        &runtime,
        &core(),
        &page_job(1, &outside),
        &done_with(capture_of(page, 1)),
        assembled(page),
        None,
        None,
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(crate::enforcer::GRANT_MISS)
    );
    assert!(!outside.join("trang-1.html").exists());

    // A name that is not bare never becomes a path (jobs::capture rules).
    for bad in ["../trang.html", ".an.html", "a/b.html", ""] {
        let mut capture = capture_of(page, 1);
        capture["filename"] = serde_json::json!(bad);
        let report = finish(
            &runtime,
            &core(),
            &page_job(1, &granted),
            &done_with(capture),
            assembled(page),
            None,
            None,
        )
        .await;
        assert_eq!(
            report.job.error.as_deref(),
            Some("file:name_rejected"),
            "{bad:?}"
        );
    }
    assert_eq!(
        std::fs::read_dir(&granted).unwrap().count(),
        0,
        "nothing written"
    );
    let _ = std::fs::remove_dir_all(&granted);
    let _ = std::fs::remove_dir_all(&outside);
}

#[tokio::test]
async fn the_old_download_report_still_takes_the_download_path() {
    // R-19: an extension without native capture still reports a download, and
    // this host still verifies it the old way — a path outside the person's
    // download folder is refused exactly as before.
    let dir = folder("legacy");
    let runtime = machine(&dir);
    let body = serde_json::json!({
        "status": "success",
        "download": { "id": 9, "path": "/etc/hosts", "bytes": 1 },
    });
    let report = finish(
        &runtime,
        &core(),
        &page_job(1, &dir),
        body.as_object().unwrap(),
        None,
        None,
        None,
    )
    .await;
    assert_eq!(report.job.status, EdgeJobStatus::Degraded);
    assert_eq!(
        report.job.degrade_reason.as_deref(),
        Some(crate::downloads::OUTSIDE_DOWNLOADS)
    );
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn only_a_page_reading_job_is_told_to_send_chunks() {
    // RED when `extension_body` advertises to every replay (a host that cannot
    // take chunks for that caller would turn each page into capture_mismatch)
    // or to none (every row goes back through Chrome Downloads).
    let job = |steps: serde_json::Value| -> EdgeJob {
        serde_json::from_value(serde_json::json!({
            "job_id": "ej_9f1c2d3e", "run_id": "run_1", "step_id": "s", "kind": "replay_web",
            "payload": { "origin": "https://posts.example.test", "steps": steps },
            "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
        }))
        .unwrap()
    };
    let page = crate::job_kinds::extension_body(&job(serde_json::json!([
        { "seq": 0, "action": "navigate", "url": "https://posts.example.test/p/1" },
        { "seq": 1, "action": "capture_page" },
    ])))
    .unwrap();
    assert_eq!(page[nc::CAPTURE_KEY], nc::NATIVE_CAPTURE);
    let download = crate::job_kinds::extension_body(&job(serde_json::json!([
        { "seq": 0, "action": "download", "filename_pattern": "*.xlsx" },
    ])))
    .unwrap();
    assert!(!download.contains_key(nc::CAPTURE_KEY));
}
