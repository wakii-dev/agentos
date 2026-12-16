//! The folder kinds through `runtime::execute` (decide, then act) and on a real
//! folder. The network call is injected, except where the client itself is what
//! is tested (a loopback server).

use std::path::PathBuf;
use std::sync::{Arc, Mutex};

use url::Url;

use super::external_upload::answer_of;
use super::*;
use crate::contracts::EdgeJobStatus;
use crate::device::DeviceLink;
use crate::keychain::{MemorySecretStore, Secret};
use crate::policy::fixtures::{far_future, pack_body, sign, signing_key};

const HOST: &str = "files.example.test";
const NAME: &str = "ma-01 - nhan vien mau - ghi chu.pdf";
const DONE: &str = "Đã xong";
const TRANSFER: &str = "ft_0123456789abcdef";

fn core() -> CoreClient {
    CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap()).unwrap()
}

struct Machine {
    runtime: DeviceRuntime,
    root: PathBuf,
}

impl Drop for Machine {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(self.root.parent().unwrap());
    }
}

fn machine_with(label: &str, edit: impl FnOnce(&mut serde_json::Value)) -> Machine {
    let base = std::env::temp_dir().join(format!("cowork-folder-{label}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&base);
    let root = base.join("ho so");
    std::fs::create_dir_all(&root).unwrap();
    let runtime = DeviceRuntime::new(
        Box::new(MemorySecretStore::default()),
        Box::new(MemorySecretStore::default()),
    );
    runtime
        .adopt(DeviceLink {
            device_id: "dev_7c4ab9e1".into(),
            status: "active".into(),
            approved_caps: vec!["file.upload".into()],
            credential: Secret::new("cred"),
            credential_kid: "kid-1".into(),
            expires_at: "2026-12-31T00:00:00Z".into(),
            gateway_url: url::Url::parse("wss://agentos.test:8443/edge/connect").unwrap(),
            server_signing_key: signing_key().verifying_key(),
            owner: Some("finance.lead".into()),
        })
        .unwrap();
    runtime.sent_marks().set_root(base.join("marks"));
    let mut body = pack_body(3, far_future());
    body["grants"] = serde_json::json!([{ "id": "grn_1", "root": root, "mode": "read_write" }]);
    body["allowlist"]["upload_hosts"] = serde_json::json!([HOST]);
    body["approval"]["write_effects"] = serde_json::json!("grant");
    edit(&mut body);
    runtime.apply_policy(&sign(&body), None).expect("pack");
    Machine { runtime, root }
}

fn machine(label: &str) -> Machine {
    machine_with(label, |_| {})
}

impl Machine {
    fn file(&self, name: &str, content: &[u8]) -> (u64, u64) {
        let path = self.root.join(name);
        std::fs::write(&path, content).unwrap();
        let meta = std::fs::metadata(path).unwrap();
        (meta.len(), modified_ms(&meta))
    }

    async fn status(&self, job: &EdgeJob) -> (EdgeJobStatus, String) {
        let report = crate::runtime::execute(&self.runtime, &core(), job)
            .await
            .job;
        let why = report.degrade_reason.map(|r| r.to_string());
        let error = report.error.map(|e| e.to_string());
        (report.status, why.or(error).unwrap_or_default())
    }
}

fn job(kind: &str, payload: serde_json::Value) -> EdgeJob {
    serde_json::from_value(serde_json::json!({
        "job_id": "ej_0123456789abcdef", "run_id": "run_1", "step_id": "gui#t1a1",
        "kind": kind, "payload": payload, "status": "queued",
        "timeout_at": "2026-12-31T00:00:00Z",
    }))
    .expect("contract job")
}

fn upload_job(identity: (u64, u64), edit: impl FnOnce(&mut serde_json::Value)) -> EdgeJob {
    let mut payload = serde_json::json!({
        "level": 2, "grant_id": "grn_1", "transfer_id": TRANSFER, "name": NAME,
        "bytes": identity.0, "modified_at": identity.1, "max_bytes": 10_485_760,
        "external_upload": {
            "url": format!("https://{HOST}/put?sig=secret"),
            "headers": { "Content-Type": "application/pdf" },
        },
    });
    edit(&mut payload);
    job("file_upload", payload)
}

fn move_job() -> EdgeJob {
    job(
        "file_move",
        serde_json::json!({
            "level": 2, "grant_id": "grn_1", "transfer_id": TRANSFER, "name": NAME,
            "done_dir": DONE,
        }),
    )
}

/// Runs an upload whose destination answers `answer`; returns what was sent.
async fn send(machine: &Machine, job: &EdgeJob, answer: PutAnswer) -> (Outcome, usize) {
    let calls = Arc::new(Mutex::new(0));
    let seen = calls.clone();
    let outcome = upload_with(&machine.runtime, job, |_, _| async move {
        *seen.lock().unwrap() += 1;
        answer
    })
    .await;
    let count = *calls.lock().unwrap();
    (outcome, count)
}

fn error(outcome: &Outcome) -> &str {
    outcome.error.as_deref().unwrap_or("")
}

// ── list ────────────────────────────────────────────────────────────────────

#[test]
fn a_listing_counts_every_file_and_says_what_it_left_out() {
    let m = machine("list");
    m.file("b.pdf", b"22");
    m.file("a.txt", b"1");
    for hidden in [".DS_Store", "Thumbs.db", "~$bang.xlsx", "desktop.ini"] {
        m.file(hidden, b"x");
    }
    std::fs::create_dir(m.root.join(DONE)).unwrap();
    std::fs::write(m.root.join(DONE).join("cu.pdf"), b"old").unwrap();

    let got = listing(&m.root, "grn_1").unwrap();

    assert_eq!(got["count"], 2);
    assert_eq!(got["skipped_hidden"], 4);
    assert_eq!(got["skipped_dirs"], 1);
    let names: Vec<_> = got["files"]
        .as_array()
        .unwrap()
        .iter()
        .map(|f| f["name"].clone())
        .collect();
    assert_eq!(names, ["a.txt", "b.pdf"]);
    assert_eq!(got["files"][1]["bytes"], 2);
    // The shape the server validates.
    serde_json::from_value::<crate::contracts::schemas::EdgeJobFileListing>(got).unwrap();
}

#[cfg(unix)]
#[test]
fn a_listing_never_opens_a_file() {
    use std::os::unix::fs::PermissionsExt as _;
    let m = machine("noopen");
    m.file("kin.pdf", b"secret");
    let path = m.root.join("kin.pdf");
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o000)).unwrap();

    assert_eq!(listing(&m.root, "grn_1").unwrap()["count"], 1);
}

#[tokio::test]
async fn a_list_job_for_a_folder_of_no_grant_is_a_grant_miss() {
    let m = machine("nogrant");
    let payload = |id: &str| serde_json::json!({ "level": 1, "grant_id": id, "done_dir": DONE });
    let (status, why) = m.status(&job("file_list", payload("grn_other"))).await;
    assert_eq!(
        (status, why.as_str()),
        (EdgeJobStatus::Degraded, "grant_miss")
    );

    let read_only = machine_with("readonly", |b| b["grants"][0]["mode"] = "read".into());
    let (_, why) = read_only.status(&job("file_list", payload("grn_1"))).await;
    assert_eq!(why, "grant_miss");
}

#[tokio::test]
async fn a_list_job_waits_for_the_pack_that_carries_its_folder() {
    let m = machine("packwait");
    let runtime = &m.runtime;
    let waiting = job(
        "file_list",
        serde_json::json!({ "level": 1, "grant_id": "grn_1", "done_dir": DONE, "policy_version": 4 }),
    );
    let newer = async {
        tokio::time::sleep(Duration::from_millis(400)).await;
        runtime
            .apply_policy(&sign(&pack_body(4, far_future())), None)
            .unwrap();
    };
    let started = tokio::time::Instant::now();
    tokio::join!(wait_for_pack(runtime, &waiting), newer);
    let took = started.elapsed();
    assert!(
        took >= Duration::from_millis(400) && took < Duration::from_secs(5),
        "{took:?}"
    );
}

// ── upload ──────────────────────────────────────────────────────────────────

#[tokio::test]
async fn an_upload_goes_only_to_a_declared_host() {
    let m = machine("host");
    let id = m.file(NAME, b"pdf");
    for url in [
        "https://evil.example.test/put",
        "https://files.example.test:8443/put",
        "https://files.example.test@evil.example.test/put",
        "https://user@files.example.test/put",
        "https://files.example.test.evil.test/put",
    ] {
        let hostile = upload_job(id, |p| p["external_upload"]["url"] = url.into());
        let (status, why) = m.status(&hostile).await;
        assert_eq!(
            (status, why.as_str()),
            (EdgeJobStatus::Degraded, "upload_host_miss"),
            "{url}"
        );
    }
    let plain = upload_job(id, |p| {
        p["external_upload"]["url"] = "http://files.example.test/".into()
    });
    assert_eq!(m.status(&plain).await.1, "payload_invalid");
}

#[tokio::test]
async fn an_upload_names_one_file_of_the_folder_and_nothing_else() {
    let m = machine("names");
    let id = m.file(NAME, b"pdf");
    std::fs::write(m.root.parent().unwrap().join("ngoai.pdf"), b"out").unwrap();
    for name in [
        "../ngoai.pdf",
        "a/b.pdf",
        "a\\b.pdf",
        "..",
        ".an.pdf",
        #[cfg(windows)]
        "x:y",
        "x\ny",
    ] {
        let hostile = upload_job(id, |p| p["name"] = name.into());
        assert_eq!(m.status(&hostile).await.1, "grant_miss", "{name:?}");
    }
    #[cfg(unix)]
    {
        let link = m.root.join("link.pdf");
        std::os::unix::fs::symlink(m.root.parent().unwrap().join("ngoai.pdf"), link).unwrap();
        let hostile = upload_job(id, |p| p["name"] = "link.pdf".into());
        assert_eq!(m.status(&hostile).await.1, "grant_miss");
    }
}

#[tokio::test]
async fn a_machine_that_may_not_write_sends_and_moves_nothing() {
    for effects in ["deny", "ask"] {
        let m = machine_with(effects, |b| b["approval"]["write_effects"] = effects.into());
        let id = m.file(NAME, b"pdf");
        assert_eq!(m.status(&upload_job(id, |_| {})).await.1, "write_denied");
        assert_eq!(m.status(&move_job()).await.1, "write_denied");
    }
}

#[tokio::test]
async fn a_repeated_upload_answers_success_and_sends_nothing() {
    let m = machine("repeat");
    let sent = upload_job(m.file(NAME, b"pdf"), |_| {});

    let (first, calls) = send(&m, &sent, PutAnswer::Stored).await;
    assert_eq!((error(&first), calls), ("", 1));
    let (again, calls) = send(&m, &sent, PutAnswer::Stored).await;
    assert_eq!((error(&again), calls), ("", 0));

    // The same transfer id for another file is a server defect, not a success.
    let other = upload_job((1, 1), |_| {});
    let (clash, calls) = send(&m, &other, PutAnswer::Stored).await;
    assert_eq!((error(&clash), calls), ("transfer_mismatch", 0));
}

#[tokio::test]
async fn a_mark_on_disk_never_holds_the_name_or_the_link() {
    let m = machine("mark");
    let sent = upload_job(m.file(NAME, b"pdf"), |_| {});
    send(&m, &sent, PutAnswer::Stored).await;
    let marks = m.root.parent().unwrap().join("marks");
    let raw = std::fs::read_to_string(marks.join(format!("{TRANSFER}.json"))).unwrap();
    assert!(
        !raw.contains("nhan vien") && !raw.contains(HOST) && !raw.contains("sig="),
        "{raw}"
    );
}

#[tokio::test]
async fn a_changed_missing_or_over_size_file_is_not_sent() {
    let m = machine("changed");
    let (bytes, at) = m.file(NAME, b"pdf");
    let cases = [
        (upload_job((bytes + 1, at), |_| {}), FILE_CHANGED),
        (upload_job((bytes, at + 1), |_| {}), FILE_CHANGED),
        (
            upload_job((bytes, at), |p| p["name"] = "khong-co.pdf".into()),
            FILE_CHANGED,
        ),
        (
            upload_job((bytes, at), |p| p["max_bytes"] = 2.into()),
            TOO_LARGE,
        ),
        (upload_job((10_485_761, at), |_| {}), TOO_LARGE),
    ];
    for (job, expected) in cases {
        let (outcome, calls) = send(&m, &job, PutAnswer::Stored).await;
        assert_eq!((error(&outcome), calls), (expected, 0));
    }
    let capped = machine_with("capped", |b| b["grants"][0]["max_bytes"] = 2.into());
    let job = upload_job(capped.file(NAME, b"pdf"), |_| {});
    assert_eq!(
        error(&send(&capped, &job, PutAnswer::Stored).await.0),
        TOO_LARGE
    );
}

#[tokio::test]
async fn an_unsigned_header_refuses_the_link() {
    let m = machine("headers");
    let id = m.file(NAME, b"pdf");
    for (name, value) in [
        ("cookie", "a=b"),
        ("host", "evil"),
        ("x-amz-acl", "a\r\nb: c"),
    ] {
        let job = upload_job(id, |p| p["external_upload"]["headers"][name] = value.into());
        let (outcome, calls) = send(&m, &job, PutAnswer::Stored).await;
        assert_eq!(
            (error(&outcome), calls),
            ("upload_link_invalid", 0),
            "{name}"
        );
    }
}

#[tokio::test]
async fn only_a_stored_file_leaves_a_mark_and_only_a_marked_file_moves() {
    let m = machine("move");
    let sent = upload_job(m.file(NAME, b"pdf"), |_| {});
    for (answer, code) in [
        (PutAnswer::Refused("http_403".into()), "http_403"),
        (PutAnswer::Unknown, UPLOAD_UNKNOWN),
    ] {
        assert_eq!(error(&send(&m, &sent, answer).await.0), code);
        assert_eq!(m.status(&move_job()).await.1, "not_sent_from_here");
        assert!(m.root.join(NAME).exists());
    }
    send(&m, &sent, PutAnswer::Stored).await;
    for _ in 0..2 {
        assert_eq!(m.status(&move_job()).await.0, EdgeJobStatus::Succeeded);
    }
    assert!(!m.root.join(NAME).exists());
    assert_eq!(std::fs::read(m.root.join(DONE).join(NAME)).unwrap(), b"pdf");
}

#[tokio::test]
async fn a_machine_that_cannot_keep_a_mark_does_not_send() {
    let m = machine("nomarks");
    let sent = upload_job(m.file(NAME, b"pdf"), |_| {});
    let blocked = m.root.parent().unwrap().join("not-a-dir");
    std::fs::write(&blocked, b"").unwrap();
    m.runtime.sent_marks().set_root(blocked.join("marks"));
    let (outcome, calls) = send(&m, &sent, PutAnswer::Stored).await;
    assert_eq!((error(&outcome), calls), (MARK_UNAVAILABLE, 0));
}

#[tokio::test]
async fn a_move_replaces_nothing_and_never_leaves_the_folder() {
    let m = machine("taken");
    let sent = upload_job(m.file(NAME, b"pdf"), |_| {});
    send(&m, &sent, PutAnswer::Stored).await;
    let done = m.root.join(DONE);
    std::fs::create_dir(&done).unwrap();
    std::fs::write(done.join(NAME), b"cu").unwrap();

    assert_eq!(m.status(&move_job()).await.1, "name_taken");
    assert_eq!(std::fs::read(done.join(NAME)).unwrap(), b"cu");
    assert_eq!(std::fs::read(m.root.join(NAME)).unwrap(), b"pdf");

    #[cfg(unix)]
    {
        std::fs::remove_dir_all(&done).unwrap();
        let outside = m.root.parent().unwrap().join("outside");
        std::fs::create_dir(&outside).unwrap();
        std::os::unix::fs::symlink(&outside, &done).unwrap();
        assert_eq!(m.status(&move_job()).await.1, "done_dir_unusable");
        assert!(m.root.join(NAME).exists());
        std::fs::remove_file(&done).unwrap();
    }
    // Edited after it was sent: it is not the file that was sent any more.
    m.file(NAME, b"pdf da sua");
    assert_eq!(m.status(&move_job()).await.1, FILE_CHANGED);
}

// ── the client ──────────────────────────────────────────────────────────────

/// Answers one request with `status` on the loopback; returns the link to it.
fn destination(status: u16) -> (Url, std::thread::JoinHandle<(String, Vec<u8>)>) {
    let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
    let url = format!("http://{}/put", server.server_addr().to_ip().unwrap());
    let next = url.clone();
    let seen = std::thread::spawn(move || {
        let mut request = server.recv().unwrap();
        let mut body = Vec::new();
        request.as_reader().read_to_end(&mut body).unwrap();
        let headers = request
            .headers()
            .iter()
            .map(|h| format!("{h}\n"))
            .collect::<String>();
        let headers = format!("{} {}\n{headers}", request.method(), request.url());
        let location = tiny_http::Header::from_bytes("Location", next.as_bytes()).unwrap();
        let answer = tiny_http::Response::empty(status).with_header(location);
        request.respond(answer).unwrap();
        (headers.to_lowercase(), body)
    });
    (url.parse().unwrap(), seen)
}

#[tokio::test]
async fn the_put_carries_the_signed_headers_and_follows_nothing() {
    for (status, expected) in [
        (200, PutAnswer::Stored),
        (204, PutAnswer::Stored),
        (307, PutAnswer::Refused("upload_redirected".into())),
        (403, PutAnswer::Refused("http_403".into())),
        (504, PutAnswer::Unknown),
    ] {
        let (url, seen) = destination(status);
        let headers = vec![("content-type".to_string(), "application/pdf".to_string())];
        let link = UploadLink {
            url,
            headers,
            form: None,
        };
        let answer = send_external(&core(), link, b"pdf".to_vec()).await;
        assert_eq!(answer, expected, "{status}");
        let (headers, body) = seen.join().unwrap();
        assert!(
            headers.contains("content-type: application/pdf"),
            "{headers}"
        );
        assert!(headers.starts_with("put /put\n"), "{headers}");
        assert!(!headers.contains("authorization"), "{headers}");
        assert_eq!(body, b"pdf");
    }
}

#[tokio::test]
async fn an_unreachable_destination_is_known_not_to_have_the_file() {
    let closed = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/put", closed.local_addr().unwrap());
    drop(closed);
    let link = UploadLink {
        url: url.parse().unwrap(),
        headers: vec![],
        form: None,
    };
    let answer = send_external(&core(), link, b"pdf".to_vec()).await;
    assert_eq!(answer, PutAnswer::Refused("upload_unreachable".into()));
}

#[test]
fn no_server_error_says_the_file_did_not_arrive() {
    let of = |code: u16| answer_of(reqwest::StatusCode::from_u16(code).unwrap());
    for code in [408, 500, 502, 503, 504, 507, 520, 524, 599] {
        assert_eq!(of(code), PutAnswer::Unknown, "{code}");
    }
    assert_eq!(of(204), PutAnswer::Stored);
    assert_eq!(of(307), PutAnswer::Refused("upload_redirected".into()));
    assert_eq!(of(403), PutAnswer::Refused("http_403".into()));
}

#[path = "folder_jobs_tests_form.rs"]
mod form;

#[tokio::test]
async fn a_restart_after_the_mark_reports_the_file_as_sent() {
    let m = machine("settle");
    let journal = crate::journal::Journal::open(m.root.parent().unwrap().join("journal")).unwrap();
    let upload = upload_job(m.file(NAME, b"pdf"), |_| {});
    journal.take_job(1, &upload).unwrap();

    // The process died before the file left: nobody can say it arrived.
    m.runtime.sent_marks().settle(&journal);
    assert!(journal.unfinished()[0].as_ref().unwrap().report.is_none());

    // It died after the mark: the owed report is success.
    assert_eq!(send(&m, &upload, PutAnswer::Stored).await.1, 1);
    m.runtime.sent_marks().settle(&journal);
    let report = journal.unfinished()[0]
        .as_ref()
        .unwrap()
        .finished_report()
        .unwrap()
        .unwrap();
    assert_eq!(report.status, EdgeJobStatus::Succeeded);
}

#[cfg(unix)]
#[test]
fn a_name_the_finder_shows_with_a_slash_is_listed_and_its_icon_file_is_not() {
    let m = machine("finder");
    m.file("KSK 12:2026.pdf", b"1");
    m.file("Icon\r", b"");
    let listed = listing(&m.root, "grn_1").unwrap();
    assert_eq!(
        (&listed["count"], &listed["skipped_hidden"]),
        (&1.into(), &1.into())
    );
    assert!(folder_scope::file_in(&m.root, "KSK 12:2026.pdf").is_ok());
}

#[cfg(unix)]
#[test]
fn a_link_put_in_place_of_the_file_is_not_opened() {
    let m = machine("nofollow");
    m.file("that.pdf", b"1");
    std::os::unix::fs::symlink(m.root.join("that.pdf"), m.root.join("link.pdf")).unwrap();
    assert!(open_no_follow(&m.root.join("link.pdf")).is_err());
}
