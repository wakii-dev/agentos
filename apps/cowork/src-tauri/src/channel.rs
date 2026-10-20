//! One attached connection, served — without Tauri, so it can be tested.
//!
//! [`crate::supervisor`] dials, handshakes and reconnects; everything that
//! happens on a connection once it is up lives here, behind the small [`Host`]
//! seam (the device runtime, the session subject, "tell the window", "run this
//! job"), so the order of events can be driven by a test with an in-memory
//! socket instead of argued in a comment.
//!
//! The rules this module holds:
//!
//! * **A job never blocks the connection** (A1/M2). It runs in a task of its
//!   own; the loop keeps sending heartbeats and reading frames — an `ack`, a
//!   policy push, a `revoke` — while it runs, and the finished report comes
//!   back over a channel and is sent from the loop. Before this, a job longer
//!   than the gateway's 60 s silence window got the socket closed under it
//!   (4408) and its real outcome was replaced by `host_restarted` next time.
//! * **Write it down, then ack it** ([`take_durably_then_ack`]) — unchanged.
//! * **A report is owed until the gateway acks it** (M4). The terminal report
//!   is journaled before it is sent, the entry remembers the outbound `seq`, and
//!   only `ack{seq}` deletes it. A report the core never took is sent again on
//!   the next attach ([`report_unfinished`]), which the server treats as a
//!   no-op if it did arrive.
//! * **`revoke` wipes and stops** ([`Channel::revoke`]): running jobs are
//!   aborted, the journal is deleted, and the link, key and rules are forgotten.
//! * **A `hello` without a pack withdraws the pack** ([`apply_offer`], A4), and
//!   the same pack offered again is a quiet no-op (D-7). Packs are verified on
//!   the frame's raw JSON ([`crate::edge::Inbound::policy_pack`], B-7).

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::future::BoxFuture;
use futures_util::{Sink, Stream};
use reqwest_websocket::Message;
use tokio::sync::mpsc;
use tokio::task::AbortHandle;

use crate::contracts::{EdgeFrame, EdgeJob};
use crate::edge::{self, EdgeError, Inbound};
use crate::jobs;
use crate::journal::{Journal, JournalError};
use crate::policy::Applied;
use crate::runtime::{self, ChannelAction, DeviceRuntime, JobReport};

/// What the loop needs from the app around it.
///
/// `Clone + 'static` because a job task takes its own copy: it runs past the
/// frame that started it, and may finish after the connection is gone.
pub trait Host: Clone + Send + Sync + 'static {
    fn device(&self) -> &DeviceRuntime;
    /// The signed-in subject, for a user-scoped pack.
    fn subject(&self) -> Option<String>;
    /// Push the device status to the window.
    fn publish(&self);
    /// "Cần đăng nhập …" — OS notification + window event.
    fn notify(&self, text: &str, job_id: &str, reason: Option<&str>);
    /// Run one job to its terminal report (`runtime::execute` in the app).
    fn execute<'a>(&'a self, job: &'a EdgeJob) -> BoxFuture<'a, JobReport>;
}

/// Why a connection ended without an error.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stop {
    /// The gateway closed cleanly: reconnect.
    Closed,
    /// The gateway revoked this machine: everything is wiped, do not redial.
    Revoked,
}

/// A job task's result, on its way back to the loop.
#[derive(Debug)]
pub struct Finished {
    pub job: EdgeJob,
    /// `false` when the journal refused the report: it is sent once, without
    /// the retry-until-acked promise, rather than not at all.
    pub journaled: bool,
}

/// Jobs running in this process, by `job_id`.
///
/// Two readers: [`report_unfinished`] must not report a job that is merely
/// still running as `host_restarted` after a reconnect, and [`Channel::revoke`]
/// aborts them.
#[derive(Debug, Default)]
pub struct Running {
    jobs: Mutex<HashMap<String, Option<AbortHandle>>>,
}

impl Running {
    fn start(&self, job_id: &str) {
        self.jobs
            .lock()
            .expect("running poisoned")
            .insert(job_id.to_string(), None);
    }

    /// Attaches the task's abort handle — only if the job has not already
    /// finished in the meantime (a fast job can beat the spawn returning).
    fn track(&self, job_id: &str, handle: AbortHandle) {
        if let Some(slot) = self.jobs.lock().expect("running poisoned").get_mut(job_id) {
            *slot = Some(handle);
        }
    }

    fn finish(&self, job_id: &str) {
        self.jobs.lock().expect("running poisoned").remove(job_id);
    }

    pub fn contains(&self, job_id: &str) -> bool {
        self.jobs
            .lock()
            .expect("running poisoned")
            .contains_key(job_id)
    }

    pub fn len(&self) -> usize {
        self.jobs.lock().expect("running poisoned").len()
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    fn abort_all(&self) {
        for (_, handle) in self.jobs.lock().expect("running poisoned").drain() {
            if let Some(handle) = handle {
                handle.abort();
            }
        }
    }
}

/// The state that outlives one connection: the journal, the jobs still
/// running, and the queue their reports come back on.
pub struct Channel {
    journal: Journal,
    running: Arc<Running>,
    done_tx: mpsc::UnboundedSender<Finished>,
    done_rx: mpsc::UnboundedReceiver<Finished>,
    heartbeat: Duration,
}

impl Channel {
    pub fn new(journal: Journal, heartbeat: Duration) -> Self {
        let (done_tx, done_rx) = mpsc::unbounded_channel();
        Self {
            journal,
            running: Arc::new(Running::default()),
            done_tx,
            done_rx,
            heartbeat,
        }
    }

    pub fn journal(&self) -> &Journal {
        &self.journal
    }

    pub fn running(&self) -> &Running {
        &self.running
    }

    /// Serves one attached connection until it closes, errors, or revokes.
    ///
    /// First settles what the journal still owes (reports not acked by the
    /// previous connection, jobs the previous process died holding), then runs
    /// the loop.
    pub async fn serve<H, S>(&mut self, host: &H, socket: &mut S) -> Result<Stop, EdgeError>
    where
        H: Host,
        S: Stream<Item = Result<Message, reqwest_websocket::Error>>
            + Sink<Message, Error = reqwest_websocket::Error>
            + Unpin,
    {
        let device = host.device();
        let running = self.running.clone();
        match report_unfinished(
            &self.journal,
            socket,
            || device.next_out(),
            |job_id| running.contains(job_id),
        )
        .await?
        {
            0 => {}
            settled => edge::observe("journal_recovered", &settled.to_string()),
        }

        let mut beat = tokio::time::interval(self.heartbeat);
        beat.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
        loop {
            tokio::select! {
                _ = beat.tick() => {
                    let in_flight = host.device().status().jobs_in_flight;
                    edge::send_frame_on(socket, &edge::heartbeat_frame(in_flight)).await?;
                }
                Some(done) = self.done_rx.recv() => {
                    self.send_finished(host.device(), socket, done).await?;
                }
                inbound = edge::next_frame(socket) => {
                    let Some(inbound) = inbound? else { return Ok(Stop::Closed) };
                    if let Some(stop) = self.handle(host, socket, inbound).await? {
                        return Ok(stop);
                    }
                }
            }
        }
    }

    /// The gateway revoked this machine: stop every job, delete the journal
    /// (the core refuses reports from a revoked machine, so the entries can
    /// never be settled, and a revoked laptop keeps no record of its work —
    /// ADR-0066 §5), and forget the link, key and rules.
    pub fn revoke(&self, device: &DeviceRuntime) {
        self.running.abort_all();
        if let Err(err) = self.journal.forget() {
            edge::observe("journal_wipe_failed", err.code());
        }
        device.revoke();
        edge::observe("revoked", "wiped");
    }

    /// Handles one frame. `Some(stop)` ends the connection.
    async fn handle<H, S>(
        &mut self,
        host: &H,
        socket: &mut S,
        inbound: Inbound,
    ) -> Result<Option<Stop>, EdgeError>
    where
        H: Host,
        S: Sink<Message, Error = reqwest_websocket::Error> + Unpin,
    {
        let device = host.device();
        let action = runtime::classify(device, &inbound.frame);
        if let Some(seq) = frame_seq(&inbound.frame) {
            // Write it down, then acknowledge it — never the other way round. A
            // duplicate is acked too (the gateway's copy is what is stale), and
            // the journal recognises it as already handled.
            let dispatched = match &action {
                ChannelAction::Run(job) => Some(job.as_ref()),
                _ => None,
            };
            if let Taken::NotDurable(err) =
                take_durably_then_ack(&self.journal, socket, seq, dispatched).await?
            {
                edge::observe("frame_not_durable", err.code());
                device.set_error(Some(err.code().to_string()));
                // A job this host cannot write down is reported as failed rather
                // than attempted: nothing was acked, so the server still knows
                // which machine had it.
                if let Some(job) = dispatched {
                    let report = jobs::aborted(job, jobs::JOURNAL_UNWRITABLE);
                    let out = device.next_out();
                    edge::send_frame_on(socket, &edge::job_frame(out, &report)?).await?;
                    host.publish();
                }
                return Ok(None);
            }
        }

        match action {
            ChannelAction::Ignore(reason) => edge::observe("frame_ignored", reason),
            ChannelAction::Revoked => {
                edge::observe("revoked", "gateway");
                self.revoke(device);
                host.publish();
                return Ok(Some(Stop::Revoked));
            }
            ChannelAction::Acked(seq) => match self.journal.report_acked(seq) {
                Ok(Some(job_id)) => edge::observe("report_acked", &job_id),
                Ok(None) => {}
                Err(err) => edge::observe("journal_forget_failed", err.code()),
            },
            ChannelAction::Policy(_) => {
                apply_offer(
                    device,
                    host.subject().as_deref(),
                    inbound.policy_pack(),
                    "push",
                );
                host.publish();
            }
            ChannelAction::Approval { job_id, approved } => edge::observe(
                "approval_result",
                &format!(
                    "{job_id}:{}",
                    if approved { "approved" } else { "rejected" }
                ),
            ),
            ChannelAction::Run(job) => {
                self.start(host, *job);
                host.publish();
            }
        }
        Ok(None)
    }

    /// Starts a job in its own task. The loop does not wait for it.
    fn start<H: Host>(&self, host: &H, job: EdgeJob) {
        let job_id = job.job_id.as_str().to_string();
        self.running.start(&job_id);
        let task = {
            let host = host.clone();
            let journal = self.journal.clone();
            let running = self.running.clone();
            let done = self.done_tx.clone();
            let job_id = job_id.clone();
            tokio::spawn(async move {
                let report = host.execute(&job).await;
                // On disk BEFORE it leaves the running set: a reconnect in
                // between then finds either a running job (left alone) or a
                // stored report (sent) — never a job it would call
                // `host_restarted`.
                let journaled = match journal.job_finished(&report.job) {
                    Ok(()) => true,
                    Err(err) => {
                        edge::observe("journal_report_unwritable", err.code());
                        false
                    }
                };
                running.finish(&job_id);
                if let Some(text) = report.notice.as_deref() {
                    host.notify(text, &job_id, report.job.degrade_reason.as_deref());
                }
                // The receiver lives as long as the `Channel`; a send error
                // means the supervisor is gone, and the journal still has it.
                let _ = done.send(Finished {
                    job: report.job,
                    journaled,
                });
                host.publish();
            })
        };
        self.running.track(&job_id, task.abort_handle());
    }

    /// Sends a finished job's report, unless it already went out on this
    /// connection ([`report_unfinished`] sends stored reports on attach) or was
    /// settled since.
    async fn send_finished<S>(
        &self,
        device: &DeviceRuntime,
        socket: &mut S,
        done: Finished,
    ) -> Result<(), EdgeError>
    where
        S: Sink<Message, Error = reqwest_websocket::Error> + Unpin,
    {
        let job_id = done.job.job_id.as_str().to_string();
        if done.journaled {
            match self.journal.entry(&job_id) {
                Some(entry) if entry.report.is_some() && entry.report_seq.is_none() => {}
                // Acked, wiped by a revoke, or already sent on attach.
                _ => return Ok(()),
            }
        }
        let seq = device.next_out();
        edge::send_frame_on(socket, &edge::job_frame(seq, &done.job)?).await?;
        if done.journaled {
            if let Err(err) = self.journal.report_sent(&job_id, seq) {
                edge::observe("journal_report_unwritable", err.code());
            }
        }
        Ok(())
    }
}

/// What a `hello` or a `policy_pack` frame offered, applied.
///
/// `None` is the gateway saying "no valid policy" (`hello.policy_pack: null`):
/// the pack in force is dropped, so every job is denied — fail closed, not "keep
/// the old rules" (A4). The same pack offered again is a no-op and is NOT an
/// error in the status card (D-7).
pub fn apply_offer(
    device: &DeviceRuntime,
    subject: Option<&str>,
    offer: Option<&serde_json::Value>,
    source: &str,
) {
    let Some(raw) = offer else {
        device.forget_policy();
        edge::observe("policy_withdrawn", source);
        return;
    };
    match device.apply_policy(raw, subject) {
        Ok(Applied::Installed(version)) => edge::observe("policy_applied", &version.to_string()),
        Ok(Applied::Unchanged(version)) => edge::observe("policy_unchanged", &version.to_string()),
        Err(err) => {
            edge::observe("policy_rejected", err.code());
            device.set_error(Some(err.to_string()));
        }
    }
}

/// Sends a terminal report for every job the journal still owes one for.
///
/// Called on each attach, before new work is taken:
///
/// * a job that **finished** but whose report was never acked gets its stored
///   report again, on a fresh sequence (M4);
/// * a job the previous process died holding gets `failed` with
///   [`crate::jobs::HOST_RESTARTED`] — journaled first, so it too is repeated
///   until acked;
/// * a job **still running in this process** is left alone (`running`): it was
///   only the connection that dropped, and its real outcome is coming.
///
/// Returns how many reports went out.
pub async fn report_unfinished<S, N, R>(
    journal: &Journal,
    sink: &mut S,
    mut next_seq: N,
    running: R,
) -> Result<usize, EdgeError>
where
    S: Sink<Message, Error = reqwest_websocket::Error> + Unpin,
    N: FnMut() -> u64,
    R: Fn(&str) -> bool,
{
    let mut settled = 0usize;
    for found in journal.unfinished() {
        let entry = match found {
            Ok(entry) => entry,
            Err(err) => {
                // Said out loud once — `Journal::unfinished` already removed it.
                edge::observe("journal_entry_unusable", err.code());
                continue;
            }
        };
        if running(&entry.job_id) {
            continue;
        }
        let report = match entry.finished_report() {
            Some(Ok(report)) => report,
            Some(Err(err)) => {
                edge::observe("journal_entry_unusable", err.code());
                let _ = journal.job_reported(&entry.job_id);
                continue;
            }
            None => match entry.to_job() {
                Ok(job) => {
                    let report = jobs::aborted(&job, jobs::HOST_RESTARTED);
                    if let Err(err) = journal.job_finished(&report) {
                        edge::observe("journal_report_unwritable", err.code());
                    }
                    report
                }
                Err(err) => {
                    edge::observe("journal_entry_unusable", err.code());
                    let _ = journal.job_reported(&entry.job_id);
                    continue;
                }
            },
        };
        let seq = next_seq();
        edge::send_frame_on(sink, &edge::job_frame(seq, &report)?).await?;
        // Kept, not forgotten: only the gateway's `ack{seq}` settles it.
        if let Err(err) = journal.report_sent(&entry.job_id, seq) {
            edge::observe("journal_report_unwritable", err.code());
        }
        settled += 1;
    }
    Ok(settled)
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
/// `ack` tells the gateway it may retire its outbox entry
/// (`contracts/schemas/edge-frame.schema.json` → `EdgeFrameAck`), so acking a
/// job that exists only in RAM hands away the server's only copy. `job` is
/// `Some` for a `job` frame and `None` for sequenced frames that leave nothing
/// to finish (a policy push, an approval result) — those still move the
/// durable mark, which keeps them from being applied twice after a restart.
pub async fn take_durably_then_ack<S>(
    journal: &Journal,
    sink: &mut S,
    seq: u64,
    job: Option<&EdgeJob>,
) -> Result<Taken, EdgeError>
where
    S: Sink<Message, Error = reqwest_websocket::Error> + Unpin,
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

/// The frame's sequence, when it has one.
pub fn frame_seq(frame: &EdgeFrame) -> Option<u64> {
    match frame {
        EdgeFrame::Job(job) => Some(job.seq.0),
        EdgeFrame::PolicyPack(pack) => Some(pack.seq.0),
        EdgeFrame::ApprovalResult(result) => Some(result.seq.0),
        _ => None,
    }
}

#[cfg(test)]
#[path = "channel_tests.rs"]
mod tests;
