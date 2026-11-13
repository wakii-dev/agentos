//! Tests for [`super`]: the ordering rules on one connection, driven through an
//! in-memory socket and a fake [`Host`] instead of a gateway and a browser.

use super::*;
use std::path::PathBuf;
use std::pin::Pin;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::task::{Context, Poll};

use crate::contracts::EdgeJobStatus;
use crate::device::DeviceLink;
use crate::keychain::{MemorySecretStore, Secret};
use crate::policy::fixtures::{far_future, pack_body, sign, signing_key};

/// A sink that records every frame **and what was already on disk when the
/// frame was written**, so "the ack comes after the write" is an observation.
struct Recorder {
    jobs_dir: PathBuf,
    frames: Vec<(serde_json::Value, bool)>,
}

impl Recorder {
    fn new(journal: &Journal) -> Self {
        Self {
            jobs_dir: journal.root().join("jobs"),
            frames: Vec::new(),
        }
    }

    fn of(&self, kind: &str) -> Vec<(serde_json::Value, bool)> {
        self.frames
            .iter()
            .filter(|(frame, _)| frame["t"] == serde_json::json!(kind))
            .cloned()
            .collect()
    }

    fn entries_on_disk(&self) -> usize {
        std::fs::read_dir(&self.jobs_dir)
            .map(|listing| {
                listing
                    .flatten()
                    .filter(|item| item.path().extension().and_then(|e| e.to_str()) == Some("json"))
                    .count()
            })
            .unwrap_or(0)
    }
}

impl Sink<Message> for Recorder {
    type Error = reqwest_websocket::Error;

    fn poll_ready(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn start_send(mut self: Pin<&mut Self>, item: Message) -> Result<(), Self::Error> {
        let Message::Text(text) = item else {
            panic!("the channel only ever sends text frames");
        };
        let frame: serde_json::Value = serde_json::from_str(&text).expect("a frame is JSON");
        let present = self.entries_on_disk() > 0;
        self.frames.push((frame, present));
        Ok(())
    }

    fn poll_flush(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn poll_close(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }
}

/// An in-memory WebSocket: the test pushes inbound messages, and reads every
/// frame the loop sent. Dropping the inbound sender is a clean close.
struct Wire {
    inbound: mpsc::UnboundedReceiver<Message>,
    sent: mpsc::UnboundedSender<serde_json::Value>,
}

impl Stream for Wire {
    type Item = Result<Message, reqwest_websocket::Error>;

    fn poll_next(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Option<Self::Item>> {
        self.inbound.poll_recv(cx).map(|message| message.map(Ok))
    }
}

impl Sink<Message> for Wire {
    type Error = reqwest_websocket::Error;

    fn poll_ready(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn start_send(self: Pin<&mut Self>, item: Message) -> Result<(), Self::Error> {
        if let Message::Text(text) = item {
            let _ = self.sent.send(serde_json::from_str(&text).expect("JSON"));
        }
        Ok(())
    }

    fn poll_flush(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }

    fn poll_close(self: Pin<&mut Self>, _: &mut Context<'_>) -> Poll<Result<(), Self::Error>> {
        Poll::Ready(Ok(()))
    }
}

fn wire() -> (
    Wire,
    mpsc::UnboundedSender<Message>,
    mpsc::UnboundedReceiver<serde_json::Value>,
) {
    let (in_tx, in_rx) = mpsc::unbounded_channel();
    let (out_tx, out_rx) = mpsc::unbounded_channel();
    (
        Wire {
            inbound: in_rx,
            sent: out_tx,
        },
        in_tx,
        out_rx,
    )
}

fn text(value: serde_json::Value) -> Message {
    Message::Text(value.to_string())
}

/// Reads what the loop sent, with a deadline: a loop that stopped serving
/// fails the test instead of hanging it.
struct Driver {
    out: mpsc::UnboundedReceiver<serde_json::Value>,
    seen: Vec<serde_json::Value>,
}

impl Driver {
    fn new(out: mpsc::UnboundedReceiver<serde_json::Value>) -> Self {
        Self {
            out,
            seen: Vec::new(),
        }
    }

    async fn until(
        &mut self,
        what: &str,
        pred: impl Fn(&serde_json::Value) -> bool,
    ) -> serde_json::Value {
        let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
        loop {
            let frame = tokio::time::timeout_at(deadline, self.out.recv())
                .await
                .unwrap_or_else(|_| panic!("timed out waiting for {what}; saw {:?}", self.seen))
                .unwrap_or_else(|| panic!("the loop stopped before {what}"));
            self.seen.push(frame.clone());
            if pred(&frame) {
                return frame;
            }
        }
    }
}

async fn eventually(what: &str, check: impl Fn() -> bool) {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    while !check() {
        assert!(tokio::time::Instant::now() < deadline, "timed out: {what}");
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
}

/// A host whose jobs run until the test opens the gate.
#[derive(Clone)]
struct FakeHost {
    device: Arc<DeviceRuntime>,
    gate: Arc<tokio::sync::Notify>,
    started: Arc<AtomicUsize>,
}

impl Host for FakeHost {
    fn device(&self) -> &DeviceRuntime {
        &self.device
    }

    fn subject(&self) -> Option<String> {
        None
    }

    fn publish(&self) {}

    fn notify(&self, _: &str, _: &str, _: Option<&str>) {}

    fn execute<'a>(&'a self, job: &'a EdgeJob) -> BoxFuture<'a, JobReport> {
        Box::pin(async move {
            self.started.fetch_add(1, Ordering::SeqCst);
            self.gate.notified().await;
            JobReport {
                job: jobs::report(
                    job,
                    EdgeJobStatus::Succeeded,
                    jobs::Outcome::default(),
                    None,
                    None,
                ),
                notice: None,
                recording: None,
            }
        })
    }
}

fn linked_host() -> FakeHost {
    let device = DeviceRuntime::new(
        Box::new(MemorySecretStore::default()),
        Box::new(MemorySecretStore::default()),
    );
    device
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
        .expect("adopt");
    FakeHost {
        device: Arc::new(device),
        gate: Arc::new(tokio::sync::Notify::new()),
        started: Arc::new(AtomicUsize::new(0)),
    }
}

fn journal(label: &str) -> Journal {
    let root = std::env::temp_dir().join(format!(
        "cowork-channel-{label}-{}-{:?}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or_default()
    ));
    let _ = std::fs::remove_dir_all(&root);
    Journal::open(&root).expect("a fresh journal")
}

fn job(job_id: &str) -> EdgeJob {
    serde_json::from_value(serde_json::json!({
        "job_id": job_id,
        "run_id": "run_2026w42_0137",
        "step_id": "download-bang-ke",
        "kind": "replay_web",
        "payload": {
            "level": 1,
            "upload": {
                "url": "https://minio.agentos.test/b/out.xlsx?X-Amz-Signature=abc",
                "object_key": "runs/run_1/out.xlsx",
            },
        },
        "status": "leased",
        "timeout_at": "2026-10-17T09:00:00Z",
    }))
    .expect("fixture job")
}

fn job_frame(seq: u64, job_id: &str) -> serde_json::Value {
    serde_json::json!({
        "v": 1, "t": "job", "seq": seq,
        "job": {
            "job_id": job_id, "run_id": "run_1", "step_id": "s1",
            "kind": "replay_web", "payload": {}, "status": "queued",
            "timeout_at": "2026-12-31T00:00:00Z",
        }
    })
}

/// Runs one future to completion without a reactor: nothing in this path
/// awaits a timer or a socket.
fn drive<T>(future: impl std::future::Future<Output = T>) -> T {
    let mut future = Box::pin(future);
    let waker = futures_util::task::noop_waker();
    let mut context = Context::from_waker(&waker);
    match future.as_mut().poll(&mut context) {
        Poll::Ready(value) => value,
        Poll::Pending => panic!("nothing in this path may block"),
    }
}

// ── A1/M2: a job does not block the connection ─────────────────────────────

#[tokio::test]
async fn a_long_job_does_not_stop_heartbeats_or_frame_reading() {
    // RED when the job is awaited inside the frame handler again (the
    // behaviour before A1/M2): no heartbeat leaves while the job runs, so the
    // gateway closes the socket (4408) under any job longer than its silence
    // window, and a `revoke` sent mid-job is never read.
    let host = linked_host();
    let journal = journal("a1");
    let mut channel = Channel::new(journal.clone(), Duration::from_millis(10));
    let (mut socket, inbound, out) = wire();
    inbound.send(text(job_frame(1, "ej_a1a1a1a1a1a1"))).unwrap();

    let gate = host.gate.clone();
    let started = host.started.clone();
    let driver = async move {
        let mut d = Driver::new(out);
        d.until("the job's ack", |f| f["t"] == "ack" && f["seq"] == 1)
            .await;
        eventually("the job started", || started.load(Ordering::SeqCst) == 1).await;
        for _ in 0..3 {
            d.until("a heartbeat while the job runs", |f| f["t"] == "heartbeat")
                .await;
        }
        assert!(
            !d.seen.iter().any(|f| f["t"] == "job"),
            "the job has not finished yet: {:?}",
            d.seen
        );
        // A frame arriving mid-job is read and acknowledged.
        inbound
            .send(text(serde_json::json!({
                "v": 1, "t": "approval_result", "seq": 2,
                "job_id": "ej_a1a1a1a1a1a1", "decision": "approved",
            })))
            .unwrap();
        d.until("the mid-job ack", |f| f["t"] == "ack" && f["seq"] == 2)
            .await;

        gate.notify_one();
        let report = d.until("the job report", |f| f["t"] == "job").await;
        assert_eq!(report["job"]["job_id"], "ej_a1a1a1a1a1a1");
        assert_eq!(report["job"]["status"], "succeeded");
        let seq = report["seq"].as_u64().expect("a sequenced report");

        // M4: owed until the gateway acks THAT sequence.
        assert_eq!(
            journal.entry("ej_a1a1a1a1a1a1").and_then(|e| e.report_seq),
            Some(seq)
        );
        inbound
            .send(text(serde_json::json!({ "v": 1, "t": "ack", "seq": seq })))
            .unwrap();
        eventually("the acked report is forgotten", || {
            journal.entry("ej_a1a1a1a1a1a1").is_none()
        })
        .await;
        drop(inbound);
    };
    let (served, ()) = tokio::join!(channel.serve(&host, &mut socket), driver);
    assert_eq!(served.expect("a clean close"), Stop::Closed);
    assert!(channel.running().is_empty());
}

#[path = "channel_tests_redelivery.rs"]
mod redelivery;
#[path = "channel_tests_write_confirm.rs"]
mod write_confirm;

// ── M4: a report is owed until acked ───────────────────────────────────────

#[tokio::test]
async fn a_report_the_gateway_never_acked_is_sent_again_on_the_next_connection() {
    // RED when the entry is dropped as soon as the report is sent (the
    // behaviour before M4): the core errored or the socket dropped before the
    // report landed, and the real outcome is gone — the run waits for
    // `timeout_at`, or worse, gets `host_restarted` for a job that succeeded.
    let host = linked_host();
    let journal = journal("m4");
    let taken = job("ej_4444aaaa4444");
    journal.take_job(1, &taken).unwrap();
    let mut done = jobs::report(
        &taken,
        EdgeJobStatus::Succeeded,
        jobs::Outcome::default(),
        Some(3),
        None,
    );
    done.payload.clear();
    journal.job_finished(&done).unwrap();
    journal.report_sent("ej_4444aaaa4444", 4).unwrap(); // the old connection

    let mut channel = Channel::new(journal.clone(), Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    let driver = async move {
        let mut d = Driver::new(out);
        let report = d.until("the re-sent report", |f| f["t"] == "job").await;
        assert_eq!(report["job"]["status"], "succeeded", "the REAL outcome");
        assert_eq!(report["job"]["error"], serde_json::Value::Null);
        assert_eq!(report["job"]["policy_version"], 3);
        let seq = report["seq"].as_u64().unwrap();
        inbound
            .send(text(serde_json::json!({ "v": 1, "t": "ack", "seq": seq })))
            .unwrap();
        eventually("settled", || journal.entry("ej_4444aaaa4444").is_none()).await;
        drop(inbound);
    };
    let (served, ()) = tokio::join!(channel.serve(&host, &mut socket), driver);
    assert_eq!(served.unwrap(), Stop::Closed);
}

#[test]
fn a_job_still_running_here_is_not_reported_as_host_restarted() {
    // RED when `report_unfinished` ignores the running set: a reconnect while
    // a job is still running would report it `failed / host_restarted`, and
    // the real outcome a minute later would arrive for a job already closed.
    let journal = journal("running");
    journal.take_job(1, &job("ej_aaaa11112222")).unwrap();
    journal.take_job(2, &job("ej_deaddeaddead")).unwrap();
    let mut sink = Recorder::new(&journal);
    let settled = drive(report_unfinished(
        &journal,
        &mut sink,
        || 7,
        |id| id == "ej_aaaa11112222",
    ))
    .unwrap();
    assert_eq!(settled, 1);
    let reports = sink.of("job");
    assert_eq!(reports.len(), 1);
    assert_eq!(reports[0].0["job"]["job_id"], "ej_deaddeaddead");
    assert!(journal.entry("ej_aaaa11112222").unwrap().report.is_none());
}

// ── A5/M1: revoke wipes and stops ──────────────────────────────────────────

#[tokio::test]
async fn a_revoke_mid_job_wipes_everything_and_ends_the_connection() {
    // RED when a `revoke` only drops the rules (the behaviour before A5): the
    // link and its credential stay, the supervisor redials for ever with a dead
    // credential, and the window keeps saying "Đã liên kết".
    let host = linked_host();
    let device = host.device.clone();
    let journal = journal("revoke");
    let mut channel = Channel::new(journal.clone(), Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    inbound.send(text(job_frame(1, "ej_eeee0000eeee"))).unwrap();

    let started = host.started.clone();
    let driver = async move {
        let mut d = Driver::new(out);
        d.until("the job's ack", |f| f["t"] == "ack").await;
        eventually("the job started", || started.load(Ordering::SeqCst) == 1).await;
        inbound
            .send(text(serde_json::json!({
                "v": 1, "t": "revoke", "device_id": "dev_7c4ab9e1", "kid": "kid-1"
            })))
            .unwrap();
        (d, inbound)
    };
    let (served, (mut d, _inbound)) = tokio::join!(channel.serve(&host, &mut socket), driver);
    assert_eq!(served.unwrap(), Stop::Revoked);

    assert!(device.link().is_none(), "no link ⇒ no redial");
    let status = device.status();
    assert_eq!(status.status.as_deref(), Some("revoked"));
    assert!(status.linked, "the card says WHY, not 'never linked'");
    assert_eq!(status.policy_version, None);
    assert!(!journal.root().exists(), "a revoked laptop keeps no record");
    assert!(channel.running().is_empty(), "the running job was aborted");
    // And the aborted job never reports.
    tokio::task::yield_now().await;
    while let Ok(frame) = d.out.try_recv() {
        assert_ne!(frame["t"], "job", "{frame}");
    }
}

// ── A4 / D-7 / B-7: policy offers ──────────────────────────────────────────

#[test]
fn a_hello_with_no_pack_withdraws_the_pack_in_force() {
    // A4. RED when `None` is skipped (the behaviour before): the machine keeps
    // acting on rules the server says are no longer valid — fail open.
    let host = linked_host();
    let pack = sign(&pack_body(1, far_future()));
    apply_offer(&host.device, None, Some(&pack), "hello");
    assert_eq!(host.device.status().policy_version, Some(1));

    apply_offer(&host.device, None, None, "hello");
    assert_eq!(host.device.status().policy_version, None);
    assert!(host.device.status().linked, "the link is untouched");
}

#[test]
fn the_same_pack_on_every_reconnect_is_not_an_error() {
    // D-7. RED when the re-offer is a Rollback again: every reconnect put
    // `policy_invalid:rollback` in the status card for a healthy machine.
    let host = linked_host();
    let pack = sign(&pack_body(2, far_future()));
    apply_offer(&host.device, None, Some(&pack), "hello");
    apply_offer(&host.device, None, Some(&pack), "hello");
    assert_eq!(host.device.status().last_error, None);
    assert_eq!(host.device.status().policy_version, Some(2));

    let mut other = pack_body(2, far_future());
    other["max_level"] = serde_json::json!(5);
    apply_offer(&host.device, None, Some(&sign(&other)), "push");
    let error = host.device.status().last_error.unwrap_or_default();
    assert!(error.contains("equivocation"), "{error}");
}

#[tokio::test]
async fn a_pushed_pack_is_verified_on_the_bytes_that_were_received() {
    // B-7, through the loop. A tenant-wide pack carries `"scope": {"user_sub":
    // null, "device_id": null}`. RED when the loop verifies a re-serialised
    // typed pack: the nulls vanish, the signature fails, and the machine is
    // left with no rules at all.
    let host = linked_host();
    let device = host.device.clone();
    let mut channel = Channel::new(journal("b7"), Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    inbound
        .send(text(serde_json::json!({
            "v": 1, "t": "policy_pack", "seq": 1,
            "policy_pack": sign(&pack_body(4, far_future())),
        })))
        .unwrap();
    let probe = device.clone();
    let driver = async move {
        let mut d = Driver::new(out);
        d.until("the pack's ack", |f| f["t"] == "ack" && f["seq"] == 1)
            .await;
        eventually("the pack is in force", || {
            probe.status().policy_version == Some(4)
        })
        .await;
        drop(inbound);
    };
    let (served, ()) = tokio::join!(channel.serve(&host, &mut socket), driver);
    assert_eq!(served.unwrap(), Stop::Closed);
    assert_eq!(device.status().last_error, None);
}

// ── Write it down, then ack it (moved from supervisor.rs) ──────────────────

#[test]
fn an_ack_is_only_sent_after_the_job_is_on_disk() {
    // RED when the ack moves ahead of the journal write: the gateway retires
    // its outbox entry for a job that exists only in RAM.
    let journal = journal("order");
    let mut sink = Recorder::new(&journal);
    let dispatched = job("ej_9f1c2d3e4a5b");

    let taken = drive(take_durably_then_ack(
        &journal,
        &mut sink,
        7,
        Some(&dispatched),
    ))
    .expect("the sink never fails");

    assert!(matches!(taken, Taken::Acked), "{taken:?}");
    let acks = sink.of("ack");
    assert_eq!(acks.len(), 1, "exactly one ack per sequenced frame");
    let (frame, journal_had_it) = &acks[0];
    assert!(
        *journal_had_it,
        "the job was NOT on disk when the ack was written: {frame}"
    );
    assert_eq!(frame["seq"], serde_json::json!(7));
    assert_eq!(frame["job_id"], serde_json::json!("ej_9f1c2d3e4a5b"));
    assert_eq!(
        edge::frame_name(&edge::parse_frame(&frame.to_string()).unwrap()),
        "ack"
    );
    assert_eq!(journal.seq().last_in, 7);
}

#[test]
fn nothing_is_acked_when_the_job_could_not_be_written_down() {
    let journal = journal("refused");
    let dispatched = job("ej_111111111111");
    std::fs::create_dir_all(journal.root().join("jobs/ej_111111111111.json"))
        .expect("block the entry path");
    let mut sink = Recorder::new(&journal);

    let taken = drive(take_durably_then_ack(
        &journal,
        &mut sink,
        4,
        Some(&dispatched),
    ))
    .expect("a refused write is not a transport failure");

    match taken {
        Taken::NotDurable(err) => assert_eq!(err.code(), "journal_unwritable"),
        other => panic!("a refused write must not be acked: {other:?}"),
    }
    assert!(sink.frames.is_empty(), "{:?}", sink.frames);
    assert_eq!(journal.seq().last_in, 0, "nothing may look handled");
}

#[test]
fn a_sequenced_frame_with_no_job_still_moves_the_durable_mark() {
    let journal = journal("policy");
    let mut sink = Recorder::new(&journal);

    let taken =
        drive(take_durably_then_ack(&journal, &mut sink, 9, None)).expect("the sink never fails");

    assert!(matches!(taken, Taken::Acked));
    assert_eq!(journal.seq().last_in, 9);
    let acks = sink.of("ack");
    assert_eq!(acks.len(), 1);
    assert_eq!(acks[0].0["job_id"], serde_json::json!(null));
    assert_eq!(journal.unfinished().len(), 0);
}

#[test]
fn reopening_after_a_crash_sends_a_final_report_for_the_job_it_was_holding() {
    // RED when `report_unfinished` is dropped — the run would then wait for
    // `timeout_at` with no outcome at all.
    let crashed = journal("recover");
    let root = crashed.root().to_path_buf();
    drive(take_durably_then_ack(
        &crashed,
        &mut Recorder::new(&crashed),
        5,
        Some(&job("ej_abc123def456")),
    ))
    .expect("take");
    drop(crashed); // the app is killed here, mid-job

    let reopened = Journal::open(&root).expect("reopen");
    let mut sink = Recorder::new(&reopened);
    let mut out = 0u64;
    let settled = drive(report_unfinished(
        &reopened,
        &mut sink,
        || {
            out += 1;
            out
        },
        |_| false,
    ))
    .expect("the sink never fails");

    assert_eq!(settled, 1);
    let reports = sink.of("job");
    assert_eq!(reports.len(), 1, "one report for one unfinished job");
    let body = &reports[0].0["job"];
    assert_eq!(body["job_id"], serde_json::json!("ej_abc123def456"));
    assert_eq!(body["status"], serde_json::json!("failed"));
    assert_eq!(body["error"], serde_json::json!(jobs::HOST_RESTARTED));
    assert!(body["finished_at"].is_string(), "{body}");
    assert_eq!(body["run_id"], serde_json::json!("run_2026w42_0137"));
    assert_eq!(body["step_id"], serde_json::json!("download-bang-ke"));
    assert_eq!(body["policy_version"], serde_json::json!(null));
    assert_eq!(body["decision_hash"], serde_json::json!(null));
    assert_eq!(
        edge::frame_name(&edge::parse_frame(&reports[0].0.to_string()).unwrap()),
        "job"
    );
    assert!(
        !reports[0].0.to_string().contains("X-Amz-Signature"),
        "{}",
        reports[0].0
    );
    // M4: still owed until the gateway acks sequence 1.
    let entry = reopened.entry("ej_abc123def456").expect("kept until acked");
    assert_eq!(entry.report_seq, Some(1));
}

#[test]
fn a_job_already_reported_is_not_reported_again_after_a_restart() {
    let journal = journal("once");
    let root = journal.root().to_path_buf();
    drive(take_durably_then_ack(
        &journal,
        &mut Recorder::new(&journal),
        2,
        Some(&job("ej_222222222222")),
    ))
    .expect("take");
    journal
        .job_reported("ej_222222222222")
        .expect("the outcome was acked");

    let reopened = Journal::open(&root).expect("reopen");
    let mut sink = Recorder::new(&reopened);
    let settled =
        drive(report_unfinished(&reopened, &mut sink, || 1, |_| false)).expect("never fails");

    assert_eq!(settled, 0, "nothing is owed");
    assert!(sink.frames.is_empty(), "{:?}", sink.frames);
    let mut seq = reopened.seq();
    assert!(!seq.accept_in(2));
}

#[test]
fn the_whole_crash_cycle_reports_each_job_until_it_is_acked() {
    // Two jobs taken, one settled before the crash: reopening reports the other
    // one only, and keeps reporting it on every attach until the ack arrives.
    let before = journal("cycle");
    let root = before.root().to_path_buf();
    for (seq, id) in [(1u64, "ej_aaaaaaaaaaaa"), (2, "ej_bbbbbbbbbbbb")] {
        drive(take_durably_then_ack(
            &before,
            &mut Recorder::new(&before),
            seq,
            Some(&job(id)),
        ))
        .expect("take");
    }
    before.job_reported("ej_aaaaaaaaaaaa").expect("settled");
    drop(before);

    let reopened = Journal::open(&root).expect("reopen");
    let mut sink = Recorder::new(&reopened);
    let mut out = 10u64;
    let settled = drive(report_unfinished(
        &reopened,
        &mut sink,
        || {
            out += 1;
            out
        },
        |_| false,
    ))
    .expect("the sink never fails");
    assert_eq!(settled, 1);
    let reports = sink.of("job");
    assert_eq!(
        reports[0].0["job"]["job_id"],
        serde_json::json!("ej_bbbbbbbbbbbb")
    );
    assert_eq!(reports[0].0["seq"], serde_json::json!(11));

    // Not acked ⇒ the next attach sends the SAME outcome again, fresh seq.
    let mut again = Recorder::new(&reopened);
    assert_eq!(
        drive(report_unfinished(&reopened, &mut again, || 20, |_| false)).unwrap(),
        1
    );
    assert_eq!(again.of("job")[0].0["job"]["error"], jobs::HOST_RESTARTED);
    assert_eq!(again.of("job")[0].0["seq"], 20);

    // Acked ⇒ nothing is owed any more.
    assert_eq!(
        reopened.report_acked(20).unwrap().as_deref(),
        Some("ej_bbbbbbbbbbbb")
    );
    let mut drained = Recorder::new(&reopened);
    assert_eq!(
        drive(report_unfinished(&reopened, &mut drained, || 99, |_| false)).unwrap(),
        0
    );
}

#[test]
fn an_entry_this_build_cannot_describe_is_dropped_instead_of_blocking_every_attach() {
    let journal = journal("unusable");
    std::fs::write(
        journal.root().join("jobs/ej_333333333333.json"),
        b"{\"not\": \"an entry\"}",
    )
    .expect("write a broken entry");
    let mut sink = Recorder::new(&journal);

    let settled =
        drive(report_unfinished(&journal, &mut sink, || 1, |_| false)).expect("never fails");

    assert_eq!(settled, 0);
    assert!(sink.frames.is_empty());
}

#[test]
fn only_sequenced_frames_are_acknowledged() {
    let frame = |value: serde_json::Value| edge::parse_frame(&value.to_string()).unwrap();
    assert_eq!(
        frame_seq(&frame(serde_json::json!({
            "v": 1, "t": "policy_pack", "seq": 9,
            "policy_pack": {
                "policy_version": 1, "issued_at": "2026-10-17T00:00:00Z",
                "expires_at": "2026-12-31T00:00:00Z", "tenant_id": "t",
                "scope": {}, "grants": [], "allowlist": { "origins": [], "apps": [] },
                "max_level": 1, "approval": { "write_effects": "ask" }, "rules": [],
                "signature": { "alg": "Ed25519", "kid": "k", "sig": "s" }
            }
        }))),
        Some(9)
    );
    assert_eq!(
        frame_seq(&frame(serde_json::json!({ "v": 1, "t": "heartbeat" }))),
        None
    );
    assert_eq!(
        frame_seq(&frame(serde_json::json!({
            "v": 1, "t": "revoke", "device_id": "dev_7c4ab9e1", "kid": "k"
        }))),
        None
    );
}
