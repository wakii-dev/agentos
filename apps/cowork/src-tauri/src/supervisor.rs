//! The loop that keeps this machine attached, and reports what it did.
//!
//! One task, started once the machine is linked ([`spawn`]). It connects,
//! proves possession of the device key, applies the policy pack the gateway
//! hands over, then serves frames until the socket drops — and reconnects with
//! [`crate::edge::backoff_delay`], except when the gateway *rejected* the
//! device, where retrying is pointless until something changes.
//!
//! Three user-visible behaviours live here:
//!
//! * **"Cần đăng nhập …"** — a job that degrades with `login_required` raises an
//!   OS notification and a webview event, because the window is usually in the
//!   background when a shift stops for a login (DE O-4).
//! * **The online dot** — the status card reads
//!   [`crate::runtime::DeviceRuntime::status`], which this loop keeps current.
//! * **A shift survives the app being killed** — a `job` frame is written to
//!   [`crate::journal`] and `fsync`ed *before* it is acked
//!   ([`take_durably_then_ack`]), and the next attach finishes the story for
//!   anything the previous process was holding ([`report_unfinished`]). Without
//!   that pair the server kept a `leased` row nobody would ever report and the
//!   run waited for `timeout_at` (review finding F-6, ledger TD-0515).

use std::sync::atomic::{AtomicBool, Ordering};

use futures_util::SinkExt;
use reqwest_websocket::Message;
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_notification::NotificationExt as _;

use crate::contracts::{EdgeFrame, EdgeJob};
use crate::edge::{self, EdgeError};
use crate::journal::{Journal, JournalError};
use crate::runtime::{self, ChannelAction};
use crate::{HostState, MAIN_WINDOW, jobs};

/// Event name carrying device status changes to the webview.
pub const DEVICE_EVENT: &str = "cowork://device";

/// Event name carrying a "a shift is waiting for you" notice.
pub const NOTICE_EVENT: &str = "cowork://notice";

/// Set while a supervisor task is running, so pressing "Liên kết máy này" twice
/// does not start two channels competing for the same lease.
static RUNNING: AtomicBool = AtomicBool::new(false);

/// Starts the channel task if one is not already running.
pub fn spawn(app: tauri::AppHandle) {
    if RUNNING.swap(true, Ordering::AcqRel) {
        return;
    }
    tauri::async_runtime::spawn(async move {
        supervise(app).await;
        RUNNING.store(false, Ordering::Release);
    });
}

/// `true` when the channel task is attached (or trying to be).
pub fn is_running() -> bool {
    RUNNING.load(Ordering::Acquire)
}

/// Publishes the current status to the webview.
fn publish(app: &tauri::AppHandle) {
    let status = app.state::<HostState>().device().status();
    let _ = app.emit_to(MAIN_WINDOW, DEVICE_EVENT, status);
}

/// Raises an OS notification and a webview event for a shift that needs a
/// person — the whole point of `awaiting_login` being resolvable.
///
/// The event carries the `job_id` as well as the text: the window's "Tôi đã
/// đăng nhập" button calls `POST /devices/jobs/{job_id}/retry`, so a notice
/// without the id would leave the person with nothing to press.
fn notify(app: &tauri::AppHandle, text: &str, job_id: &str, reason: Option<&str>) {
    let _ = app
        .notification()
        .builder()
        .title("RAI Cowork")
        .body(text)
        .show();
    let _ = app.emit_to(
        MAIN_WINDOW,
        NOTICE_EVENT,
        serde_json::json!({
            "text": text,
            "job_id": job_id,
            "reason": reason,
        }),
    );
}

/// Connect → handshake → serve → reconnect, until the device is unlinked or
/// rejected.
async fn supervise(app: tauri::AppHandle) {
    let mut attempt = 0u32;
    // The journal is opened once, before the first dial, and the channel does
    // not run without it: a machine that cannot write a job down cannot promise
    // to keep it, and acking anyway is precisely the silent loss this guards
    // (§0 — fail loud rather than degrade quietly into the old behaviour).
    let journal = match open_journal(&app) {
        Ok(journal) => journal,
        Err(err) => {
            edge::observe("journal_unavailable", err.code());
            let state = app.state::<HostState>();
            state.device().set_error(Some(err.code().to_string()));
            state.device().set_online(false);
            publish(&app);
            return;
        }
    };
    // What the previous run durably handled. Without this the counter would
    // start at zero on every launch and a frame the gateway replays would be
    // done a second time.
    let durable = journal.seq();
    if durable.last_in > 0 {
        app.state::<HostState>().device().accept_in(durable.last_in);
        edge::observe("journal_resumed", &durable.last_in.to_string());
    }
    loop {
        let state = app.state::<HostState>();
        let Some(link) = state.device().link() else {
            // Unlinked while we were waiting: nothing to attach to.
            return;
        };
        match attach_once(&app, &link, &journal).await {
            Ok(()) => {
                // A clean close: the gateway is cycling, come back promptly.
                attempt = 0;
            }
            Err(err) => {
                edge::observe("channel_closed", err.code());
                app.state::<HostState>()
                    .device()
                    .set_error(Some(err.code().to_string()));
                if !runtime::should_retry(&err) {
                    app.state::<HostState>().device().set_online(false);
                    publish(&app);
                    edge::observe("channel_abandoned", err.code());
                    return;
                }
                attempt = attempt.saturating_add(1);
            }
        }
        app.state::<HostState>().device().set_online(false);
        publish(&app);
        tokio::time::sleep(edge::backoff_delay(attempt)).await;
    }
}

/// This machine's journal, under the app's own data directory.
///
/// One directory per `device_id` ([`Journal::for_device`]), so a machine that is
/// unlinked and enrolled again starts with an empty journal instead of
/// inheriting the previous registration's sequence mark.
fn open_journal(app: &tauri::AppHandle) -> Result<Journal, JournalError> {
    let device_id = app
        .state::<HostState>()
        .device()
        .status()
        .device_id
        .ok_or_else(|| JournalError::Path("unlinked".into()))?;
    let root = app
        .path()
        .app_data_dir()
        .map_err(|err| JournalError::Path(err.to_string()))?;
    Journal::for_device(&root, &device_id)
}

/// One connection, from dial to drop.
async fn attach_once(
    app: &tauri::AppHandle,
    link: &crate::device::DeviceLink,
    journal: &Journal,
) -> Result<(), EdgeError> {
    let state = app.state::<HostState>();
    let key = state
        .device()
        .key()
        .map_err(|e| EdgeError::Handshake(e.code().to_string()))?;

    let mut socket =
        edge::connect(state.core(), &link.gateway_url, link.credential.expose()).await?;

    let mut seq = state.device().seq();
    let hello = edge::handshake(&mut socket, &key, &mut seq).await?;
    state.device().resume_from(seq.last_out);
    state.device().set_online(true);
    state.device().set_error(None);
    edge::observe("attached", hello.lease_id.as_str());

    // The pack that came with the hello. `None` means no valid policy, which
    // denies every job — applied as-is rather than treated as "no restriction".
    if let Some(pack) = hello.policy_pack.as_ref() {
        apply_pack(app, pack);
    }
    publish(app);

    // Anything the previous process took and never reported is settled first,
    // before new work is accepted: the server is holding a `leased` row for it,
    // and until a report arrives the run waits for its deadline.
    let device = state.device();
    match report_unfinished(journal, &mut socket, || device.next_out()).await {
        Ok(0) => {}
        Ok(settled) => edge::observe("journal_recovered", &settled.to_string()),
        Err(err) => return Err(err),
    }

    let mut beat = tokio::time::interval(edge::HEARTBEAT_PERIOD);
    beat.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);

    loop {
        tokio::select! {
            _ = beat.tick() => {
                let in_flight = app.state::<HostState>().device().status().jobs_in_flight;
                edge::send_frame(&mut socket, &edge::heartbeat_frame(in_flight)).await?;
            }
            inbound = edge::next_frame(&mut socket) => {
                let Some(frame) = inbound? else { return Ok(()) };
                if handle(app, &mut socket, journal, frame).await? {
                    return Ok(());
                }
            }
        }
    }
}

/// Sends a terminal report for every job the journal still owes one for.
///
/// Called on each attach. The report is `failed` with
/// [`crate::jobs::HOST_RESTARTED`] — see that constant for why it is not a
/// degrade — so a shift that was interrupted ends with a reason within seconds
/// of the app reopening instead of at `timeout_at`.
///
/// Returns how many reports went out. Generic over the sink so the behaviour can
/// be driven by a test without a live socket (`edge::send_frame_on`).
pub async fn report_unfinished<S, N>(
    journal: &Journal,
    sink: &mut S,
    mut next_seq: N,
) -> Result<usize, EdgeError>
where
    S: SinkExt<Message, Error = reqwest_websocket::Error> + Unpin,
    N: FnMut() -> u64,
{
    let mut settled = 0usize;
    for found in journal.unfinished() {
        let entry = match found {
            Ok(entry) => entry,
            Err(err) => {
                // A file that is not an entry this build understands. Said out
                // loud once — `Journal::unfinished` has already removed it, so
                // the next attach is not stuck retrying something it cannot
                // describe.
                edge::observe("journal_entry_unusable", err.code());
                continue;
            }
        };
        let job = match entry.to_job() {
            Ok(job) => job,
            Err(err) => {
                edge::observe("journal_entry_unusable", err.code());
                let _ = journal.job_reported(&entry.job_id);
                continue;
            }
        };
        let report = jobs::aborted(&job, jobs::HOST_RESTARTED);
        edge::send_frame_on(sink, &edge::job_frame(next_seq(), &report)?).await?;
        // Forgotten only AFTER the frame is away — see `Journal::job_reported`.
        if let Err(err) = journal.job_reported(&entry.job_id) {
            edge::observe("journal_forget_failed", err.code());
        }
        settled += 1;
    }
    Ok(settled)
}

/// Verifies and installs a pack, reporting the outcome. Returns nothing: a pack
/// that fails verification leaves the previous one in force, and with none in
/// force every job is denied.
fn apply_pack(app: &tauri::AppHandle, pack: &crate::contracts::PolicyPack) {
    let state = app.state::<HostState>();
    let raw = match serde_json::to_value(pack) {
        Ok(raw) => raw,
        Err(err) => {
            edge::observe("policy_unreadable", &err.to_string());
            return;
        }
    };
    match state
        .device()
        .apply_policy(&raw, state.subject().as_deref())
    {
        Ok(version) => edge::observe("policy_applied", &version.to_string()),
        Err(err) => {
            edge::observe("policy_rejected", err.code());
            state.device().set_error(Some(err.to_string()));
        }
    }
}

/// What happened when the channel tried to take a sequenced frame.
///
/// Separate from [`EdgeError`] because "the disk refused" and "the socket died"
/// need different answers: the first leaves the connection healthy and owes the
/// server a report, the second ends the connection.
#[derive(Debug)]
pub enum Taken {
    /// On disk, `fsync`ed, and acknowledged.
    Acked,
    /// Not written down, so **not** acknowledged: the gateway keeps its outbox
    /// entry and the caller must not pretend the frame was taken.
    NotDurable(JournalError),
}

/// Writes a sequenced frame down, then acknowledges it. In that order.
///
/// The order is the contract. `ack` tells the gateway it may retire its outbox
/// entry (`contracts/schemas/edge-frame.schema.json` → `EdgeFrameAck`: "either
/// side confirming it durably took a sequence … unacknowledged frames stay in
/// the per-device outbox"), so acking a job that exists only in RAM hands away
/// the server's only copy. `job` is `Some` for a `job` frame and `None` for the
/// sequenced frames that leave nothing to finish (a policy push, an approval
/// result) — those still move the durable mark, which is what keeps them from
/// being applied twice after a restart.
///
/// Generic over the sink so a test can observe what was on disk at the moment
/// the ack was written.
pub async fn take_durably_then_ack<S>(
    journal: &Journal,
    sink: &mut S,
    seq: u64,
    job: Option<&EdgeJob>,
) -> Result<Taken, EdgeError>
where
    S: SinkExt<Message, Error = reqwest_websocket::Error> + Unpin,
{
    let written = match job {
        Some(job) => journal.take_job(seq, job),
        None => journal.take_seq(seq),
    };
    if let Err(err) = written {
        return Ok(Taken::NotDurable(err));
    }
    let job_id = job.map(|job| job.job_id.as_str());
    edge::send_frame_on(sink, &edge::ack_frame(seq, job_id)).await?;
    Ok(Taken::Acked)
}

/// Handles one frame. `Ok(true)` means "stop this connection".
async fn handle(
    app: &tauri::AppHandle,
    socket: &mut reqwest_websocket::WebSocket,
    journal: &Journal,
    frame: EdgeFrame,
) -> Result<bool, EdgeError> {
    let state = app.state::<HostState>();
    let action = runtime::classify(state.device(), &frame);
    if let Some(seq) = frame_seq(&frame) {
        // Write it down, then acknowledge it — never the other way round. A
        // duplicate is acked too (the gateway's copy is what is stale), and the
        // journal recognises it as already handled rather than writing it again.
        let dispatched = match &action {
            ChannelAction::Run(job) => Some(job.as_ref()),
            _ => None,
        };
        if let Taken::NotDurable(err) =
            take_durably_then_ack(journal, socket, seq, dispatched).await?
        {
            edge::observe("frame_not_durable", err.code());
            state.device().set_error(Some(err.code().to_string()));
            // A job this host cannot write down is reported as failed rather
            // than attempted: the run ends with a reason instead of waiting for
            // `timeout_at`, and nothing was acked, so the server still knows
            // which machine had it.
            if let Some(job) = dispatched {
                let report = jobs::aborted(job, jobs::JOURNAL_UNWRITABLE);
                let out = state.device().next_out();
                edge::send_frame(socket, &edge::job_frame(out, &report)?).await?;
                publish(app);
            }
            return Ok(false);
        }
    }

    match action {
        ChannelAction::Ignore(reason) => {
            edge::observe("frame_ignored", reason);
            Ok(false)
        }
        ChannelAction::Revoked => {
            edge::observe("revoked", "gateway");
            state.device().revoke();
            // The credential is dead, so the core will refuse a report from
            // this machine (`devices/jobs.py::report`): the entries can never be
            // settled, and a revoked laptop keeps no record of the work it was
            // doing (ADR-0066 §5).
            if let Err(err) = journal.forget() {
                edge::observe("journal_wipe_failed", err.code());
            }
            publish(app);
            // The socket is closed by the gateway right after this frame; stop
            // the loop so nothing else is attempted with a dead credential.
            Ok(true)
        }
        ChannelAction::Policy(_) => {
            if let EdgeFrame::PolicyPack(pack) = &frame {
                apply_pack(app, &pack.policy_pack);
                publish(app);
            }
            Ok(false)
        }
        ChannelAction::Approval { job_id, approved } => {
            edge::observe(
                "approval_result",
                &format!(
                    "{job_id}:{}",
                    if approved { "approved" } else { "rejected" }
                ),
            );
            Ok(false)
        }
        ChannelAction::Run(job) => {
            let report = runtime::execute(state.device(), state.core(), &job).await;
            if let Some(text) = report.notice.as_deref() {
                notify(
                    app,
                    text,
                    report.job.job_id.as_str(),
                    report.job.degrade_reason.as_deref(),
                );
            }
            let seq = state.device().next_out();
            edge::send_frame(socket, &edge::job_frame(seq, &report.job)?).await?;
            // The server has the outcome now, so this host no longer owes a
            // report for it. Forgotten after the send, not before: a crash in
            // between repeats the report on the next attach, which the server
            // ignores, while the other order would lose it.
            if let Err(err) = journal.job_reported(report.job.job_id.as_str()) {
                edge::observe("journal_forget_failed", err.code());
            }
            publish(app);
            Ok(false)
        }
    }
}

/// The frame's sequence, when it has one.
fn frame_seq(frame: &EdgeFrame) -> Option<u64> {
    match frame {
        EdgeFrame::Job(job) => Some(job.seq.0),
        EdgeFrame::PolicyPack(pack) => Some(pack.seq.0),
        EdgeFrame::ApprovalResult(result) => Some(result.seq.0),
        _ => None,
    }
}

/// Starts the native-messaging listener, so the browser extension can attach.
pub fn spawn_bridge(app: tauri::AppHandle) {
    let bridge = app.state::<HostState>().device().bridge();
    tauri::async_runtime::spawn(async move {
        if let Err(err) = crate::bridge::listen(bridge).await {
            // Fail loud in the log: without this listener "ghi thao tác" cannot
            // work, and the UI would only be able to say "chưa kết nối".
            eprintln!("agentos_cowork_native listen_failed={}", err.code());
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::{Path, PathBuf};
    use std::pin::Pin;
    use std::task::{Context, Poll};

    /// A sink that records every frame **and what was already on disk when the
    /// frame was written**.
    ///
    /// That second half is the point: it makes "the ack comes after the write"
    /// an observation rather than a comment. Moving the ack ahead of the journal
    /// write turns `journal_had` into `false` and the ordering test goes red.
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

        /// Frames of one type, with the "was it on disk yet" flag.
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
                        .filter(|item| {
                            item.path().extension().and_then(|e| e.to_str()) == Some("json")
                        })
                        .count()
                })
                .unwrap_or(0)
        }
    }

    impl futures_util::Sink<Message> for Recorder {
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

    fn journal(label: &str) -> Journal {
        let root = std::env::temp_dir().join(format!(
            "cowork-supervisor-{label}-{}-{:?}",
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

    /// Runs one future to completion without a reactor: nothing in this path
    /// awaits a timer or a socket, so a real runtime would only add a dependency
    /// and hide a future that secretly blocks.
    fn drive<T>(future: impl std::future::Future<Output = T>) -> T {
        let mut future = Box::pin(future);
        let waker = futures_util::task::noop_waker();
        let mut context = Context::from_waker(&waker);
        match future.as_mut().poll(&mut context) {
            Poll::Ready(value) => value,
            Poll::Pending => panic!("nothing in this path may block"),
        }
    }

    #[test]
    fn the_supervisor_starts_at_most_once() {
        // RED when the guard is dropped: two channels would compete for one
        // lease, and the gateway would see the device flapping.
        assert!(!is_running());
        assert!(!RUNNING.swap(true, Ordering::AcqRel));
        assert!(RUNNING.swap(true, Ordering::AcqRel), "already running");
        RUNNING.store(false, Ordering::Release);
        assert!(!is_running());
    }

    #[test]
    fn an_ack_is_only_sent_after_the_job_is_on_disk() {
        // RED when the ack moves ahead of the journal write (the behaviour
        // before T-13): the gateway retires its outbox entry for a job that
        // exists only in RAM, so a host that dies a moment later leaves the run
        // waiting for `timeout_at` with nobody able to report it.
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
        // The ack names the job, so a support bundle can be read.
        assert_eq!(frame["job_id"], serde_json::json!("ej_9f1c2d3e4a5b"));
        // It is a contract frame, not a hand-shaped body.
        assert_eq!(
            edge::frame_name(&edge::parse_frame(&frame.to_string()).unwrap()),
            "ack"
        );
        // And the durable mark moved with it.
        assert_eq!(journal.seq().last_in, 7);
    }

    #[test]
    fn nothing_is_acked_when_the_job_could_not_be_written_down() {
        // The other half of the same promise: if the disk refuses, this machine
        // must NOT claim the frame. The gateway keeps its outbox entry and the
        // caller reports the job failed instead of attempting it.
        let journal = journal("refused");
        let dispatched = job("ej_111111111111");
        // A directory where the entry file must go makes `File::create` fail on
        // every platform.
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
        assert!(
            sink.frames.is_empty(),
            "no frame may be sent at all: {:?}",
            sink.frames
        );
        assert_eq!(journal.seq().last_in, 0, "nothing may look handled");
    }

    #[test]
    fn a_sequenced_frame_with_no_job_still_moves_the_durable_mark() {
        // A policy push leaves nothing to finish, but it must not be applied
        // twice after a restart.
        let journal = journal("policy");
        let mut sink = Recorder::new(&journal);

        let taken = drive(take_durably_then_ack(&journal, &mut sink, 9, None))
            .expect("the sink never fails");

        assert!(matches!(taken, Taken::Acked));
        assert_eq!(journal.seq().last_in, 9);
        let acks = sink.of("ack");
        assert_eq!(acks.len(), 1);
        // No `job_id`, because the frame was not about one job.
        assert_eq!(acks[0].0["job_id"], serde_json::json!(null));
        assert_eq!(journal.unfinished().len(), 0);
    }

    #[test]
    fn reopening_after_a_crash_sends_a_final_report_for_the_job_it_was_holding() {
        // The restart story end to end on this side: the previous process took
        // the job (it is on disk), died before reporting, and the next attach
        // settles it. RED when `report_unfinished` is dropped — the run would
        // then wait for `timeout_at` with no outcome at all.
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
        let settled = drive(report_unfinished(&reopened, &mut sink, || {
            out += 1;
            out
        }))
        .expect("the sink never fails");

        assert_eq!(settled, 1);
        let reports = sink.of("job");
        assert_eq!(reports.len(), 1, "one report for one unfinished job");
        let body = &reports[0].0["job"];
        assert_eq!(body["job_id"], serde_json::json!("ej_abc123def456"));
        assert_eq!(body["status"], serde_json::json!("failed"));
        // A reason a person can read, not a silent death.
        assert_eq!(body["error"], serde_json::json!(jobs::HOST_RESTARTED));
        assert!(body["finished_at"].is_string(), "{body}");
        // The server matches on these, so they must be the dispatched values.
        assert_eq!(body["run_id"], serde_json::json!("run_2026w42_0137"));
        assert_eq!(body["step_id"], serde_json::json!("download-bang-ke"));
        // No decision is claimed for a job that never ran.
        assert_eq!(body["policy_version"], serde_json::json!(null));
        assert_eq!(body["decision_hash"], serde_json::json!(null));
        // The report is a contract frame the gateway will accept.
        assert_eq!(
            edge::frame_name(&edge::parse_frame(&reports[0].0.to_string()).unwrap()),
            "job"
        );
        // And nothing from the payload survived the restart to get here.
        assert!(
            !reports[0].0.to_string().contains("X-Amz-Signature"),
            "{}",
            reports[0].0
        );
    }

    #[test]
    fn a_job_already_reported_is_not_reported_again_after_a_restart() {
        // RED when the journal entry is not removed once the report is away:
        // every attach from then on would re-report finished work, and a
        // `failed` report for a job that actually succeeded is a wrong answer
        // the server would have to defend itself against.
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
            .expect("the outcome went out");

        let reopened = Journal::open(&root).expect("reopen");
        let mut sink = Recorder::new(&reopened);
        let settled =
            drive(report_unfinished(&reopened, &mut sink, || 1)).expect("the sink never fails");

        assert_eq!(settled, 0, "nothing is owed");
        assert!(sink.frames.is_empty(), "{:?}", sink.frames);
        // The sequence mark survives, so the frame itself is still a duplicate.
        let mut seq = reopened.seq();
        assert!(!seq.accept_in(2));
    }

    #[test]
    fn the_whole_crash_cycle_reports_each_job_exactly_once() {
        // Two jobs taken, one reported before the crash: reopening must settle
        // the other one and only that one, in arrival order.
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
        let settled = drive(report_unfinished(&reopened, &mut sink, || {
            out += 1;
            out
        }))
        .expect("the sink never fails");

        assert_eq!(settled, 1);
        let reports = sink.of("job");
        assert_eq!(
            reports[0].0["job"]["job_id"],
            serde_json::json!("ej_bbbbbbbbbbbb")
        );
        assert_eq!(reports[0].0["seq"], serde_json::json!(11));
        // Running it again settles nothing: the journal is empty now.
        let mut again = Recorder::new(&reopened);
        assert_eq!(
            drive(report_unfinished(&reopened, &mut again, || 99)).expect("drained"),
            0
        );
    }

    #[test]
    fn an_entry_this_build_cannot_describe_is_dropped_instead_of_blocking_every_attach() {
        // Fail loud, then move on: a file that is not an entry cannot become a
        // report, and keeping it would make every future attach retry it.
        let journal = journal("unusable");
        std::fs::write(
            journal.root().join("jobs/ej_333333333333.json"),
            b"{\"not\": \"an entry\"}",
        )
        .expect("write a broken entry");
        let mut sink = Recorder::new(&journal);

        let settled =
            drive(report_unfinished(&journal, &mut sink, || 1)).expect("the sink never fails");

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

    #[test]
    fn the_journal_lives_under_the_app_data_directory_per_device() {
        // The path rule, without a Tauri app: one directory per device id, under
        // the journal's own folder. `open_journal` resolves the first half from
        // the app handle and hands the second half to `Journal::for_device`.
        let base = Path::new("/tmp/cowork-app-data");
        let journal = Journal::for_device(base, "dev_7c4ab9e1").expect("a device journal");
        assert_eq!(
            journal.root(),
            base.join(crate::journal::JOURNAL_DIR).join("dev_7c4ab9e1")
        );
        let _ = std::fs::remove_dir_all(base.join(crate::journal::JOURNAL_DIR));
    }
}
