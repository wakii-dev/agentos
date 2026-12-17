//! Where a paused job's question waits, and where its answer comes back
//! (spec mcp-enablement R-13).
//!
//! A job runs in its own task and cannot touch the socket (`crate::channel`:
//! "a job never blocks the connection"). So the question goes into a queue the
//! channel loop drains — it assigns the outbound `seq`, sends the
//! `approval_request` frame and raises the notification — and the answer comes
//! back to a per-job waiter that the loop fulfils when the gateway's
//! `approval_result` for that `job_id` arrives ([`answer_from`]).
//!
//! The queue outlives a connection (it lives in `crate::runtime::DeviceRuntime`),
//! so a question asked while the channel is down goes out on the next attach.
//! A waiter nobody answers is not a hang: the job waits on it under a deadline
//! and withdraws it ([`ApprovalGate::withdraw`]) when the deadline passes.

use std::collections::HashMap;
use std::sync::Mutex;

use chrono::{DateTime, Utc};
use tokio::sync::{mpsc, oneshot};

use crate::contracts::EdgeJobKind;
use crate::contracts::schemas::EdgeFrameApprovalResultDecision as Verdict;
use crate::edge::{ApprovalAsk, EdgeError, Inbound};

/// One question, as the job asks it. Becomes an `approval_request` frame.
#[derive(Debug, Clone)]
pub struct PendingAsk {
    pub job_id: String,
    pub kind: EdgeJobKind,
    pub level: u8,
    /// Plain text, ≤ 1024 chars (`crate::write_confirm::summary_text`).
    pub summary: String,
    pub origin: Option<String>,
    /// `payload.confirm.summary_hash`: what the person is asked about.
    pub decision_hash: String,
    pub expires_at: DateTime<Utc>,
    /// The OS notification raised when the question goes out.
    pub notice: String,
}

impl PendingAsk {
    /// The wire frame, on the sequence the channel assigns.
    pub fn frame(&self, seq: u64) -> Result<serde_json::Value, EdgeError> {
        crate::edge::approval_request_frame(
            seq,
            &ApprovalAsk {
                job_id: &self.job_id,
                kind: &self.kind,
                level: self.level,
                effect: &crate::contracts::EdgeFrameEffect::Write,
                summary: &self.summary,
                paths: &[],
                origin: self.origin.as_deref(),
                decision_hash: &self.decision_hash,
                expires_at: self.expires_at,
            },
        )
    }
}

/// What the gateway answered for one job.
#[derive(Debug, Clone)]
pub struct ApprovalAnswer {
    pub decision: Verdict,
    /// Echo of the request's hash, when the server sent one.
    pub decision_hash: Option<String>,
    /// `approval_ref` **as received** — verified on its raw bytes, never on a
    /// re-serialisation of the generated struct.
    pub approval_ref: Option<serde_json::Value>,
}

/// Questions out, answers in.
pub struct ApprovalGate {
    tx: mpsc::UnboundedSender<PendingAsk>,
    rx: tokio::sync::Mutex<mpsc::UnboundedReceiver<PendingAsk>>,
    waiters: Mutex<HashMap<String, oneshot::Sender<ApprovalAnswer>>>,
    /// `approval_id` → `expires_at` of every reference this host has acted on.
    /// A reference is single use: the same one handed back again (a redelivered
    /// job, a replaying relay) is refused until it would have expired anyway.
    consumed: Mutex<HashMap<String, DateTime<Utc>>>,
}

impl Default for ApprovalGate {
    fn default() -> Self {
        let (tx, rx) = mpsc::unbounded_channel();
        Self {
            tx,
            rx: tokio::sync::Mutex::new(rx),
            waiters: Mutex::new(HashMap::new()),
            consumed: Mutex::new(HashMap::new()),
        }
    }
}

impl ApprovalGate {
    /// Marks a verified reference used. `false` = it was already used (refuse
    /// it). Entries past their expiry are dropped — an expired reference fails
    /// `verify_ref` on its own.
    pub fn consume_ref(
        &self,
        approval_id: &str,
        expires_at: DateTime<Utc>,
        now: DateTime<Utc>,
    ) -> bool {
        let mut consumed = self.consumed.lock().expect("gate poisoned");
        consumed.retain(|_, until| *until > now);
        if consumed.contains_key(approval_id) {
            return false;
        }
        consumed.insert(approval_id.to_string(), expires_at);
        true
    }

    /// Registers the waiter, THEN queues the question — an answer can never
    /// arrive before someone is waiting for it. A second ask for the same job
    /// replaces the first waiter (its receiver sees a closed channel).
    pub fn ask(&self, ask: PendingAsk) -> oneshot::Receiver<ApprovalAnswer> {
        let (tx, rx) = oneshot::channel();
        self.waiters
            .lock()
            .expect("gate poisoned")
            .insert(ask.job_id.clone(), tx);
        // The receiver lives as long as the gate, so this cannot fail.
        let _ = self.tx.send(ask);
        rx
    }

    /// The job stopped waiting (deadline, cancel): forget its waiter.
    pub fn withdraw(&self, job_id: &str) {
        self.waiters.lock().expect("gate poisoned").remove(job_id);
    }

    /// Every job was stopped: no question of theirs goes out, no answer is waited for.
    pub fn clear(&self) {
        self.waiters.lock().expect("gate poisoned").clear();
        // Held only by a connection that is being served; there is none here.
        if let Ok(mut queued) = self.rx.try_lock() {
            while queued.try_recv().is_ok() {}
        }
    }

    /// Hands an answer to the job waiting for it. `false` = nobody was
    /// (already timed out, or a result for a job this host never paused).
    pub fn deliver(&self, job_id: &str, answer: ApprovalAnswer) -> bool {
        let waiter = self.waiters.lock().expect("gate poisoned").remove(job_id);
        waiter.is_some_and(|tx| tx.send(answer).is_ok())
    }

    /// The channel's half: an inbound `approval_result` goes to its job's
    /// waiter. One not waited for (late, or never asked) is logged and dropped.
    pub fn deliver_frame(&self, inbound: &Inbound) {
        if let Some((job_id, answer)) = answer_from(inbound) {
            let delivered = self.deliver(&job_id, answer);
            crate::edge::observe("approval_result", &format!("{job_id}:{delivered}"));
        }
    }

    /// `true` while a job is waiting for its answer.
    pub fn is_waiting(&self, job_id: &str) -> bool {
        self.waiters
            .lock()
            .expect("gate poisoned")
            .contains_key(job_id)
    }

    /// The next question to send. Cancel-safe: dropped inside `select!`, it
    /// loses nothing (the item stays queued).
    pub async fn next_ask(&self) -> Option<PendingAsk> {
        self.rx.lock().await.recv().await
    }
}

/// Reads an `approval_result` frame into `(job_id, answer)`; `None` for any
/// other frame.
pub fn answer_from(inbound: &Inbound) -> Option<(String, ApprovalAnswer)> {
    let crate::contracts::EdgeFrame::ApprovalResult(result) = &inbound.frame else {
        return None;
    };
    Some((
        result.job_id.as_str().to_string(),
        ApprovalAnswer {
            decision: result.decision,
            decision_hash: result.decision_hash.as_ref().map(|h| h.to_string()),
            approval_ref: inbound
                .raw
                .get("approval_ref")
                .filter(|r| !r.is_null())
                .cloned(),
        },
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ask(job_id: &str) -> PendingAsk {
        PendingAsk {
            job_id: job_id.into(),
            kind: EdgeJobKind::ReplayWeb,
            level: 3,
            summary: "Gửi biểu mẫu".into(),
            origin: Some("https://portal.test".into()),
            decision_hash: "a".repeat(64),
            expires_at: "2026-12-31T00:00:00Z".parse().unwrap(),
            notice: "Cần bạn xác nhận".into(),
        }
    }

    fn answer(decision: Verdict) -> ApprovalAnswer {
        ApprovalAnswer {
            decision,
            decision_hash: None,
            approval_ref: None,
        }
    }

    #[tokio::test]
    async fn a_question_goes_out_and_its_answer_reaches_only_its_job() {
        let gate = ApprovalGate::default();
        let waiting = gate.ask(ask("ej_0000000a"));
        let queued = gate.next_ask().await.expect("queued");
        assert_eq!(queued.job_id, "ej_0000000a");
        assert!(!gate.deliver("ej_0000000b", answer(Verdict::Approved)));
        assert!(gate.is_waiting("ej_0000000a"));
        assert!(gate.deliver("ej_0000000a", answer(Verdict::Rejected)));
        assert_eq!(waiting.await.unwrap().decision, Verdict::Rejected);
        assert!(!gate.is_waiting("ej_0000000a"), "a waiter is single-use");
    }

    #[test]
    fn a_withdrawn_waiter_takes_no_late_answer() {
        let gate = ApprovalGate::default();
        let _waiting = gate.ask(ask("ej_0000000a"));
        gate.withdraw("ej_0000000a");
        assert!(!gate.deliver("ej_0000000a", answer(Verdict::Approved)));
    }

    #[test]
    fn the_frame_is_a_write_question_carrying_the_summary_hash() {
        let frame = ask("ej_0000000a").frame(7).unwrap();
        assert_eq!(frame["t"], "approval_request");
        assert_eq!(frame["seq"], 7);
        assert_eq!(frame["effect"], "write");
        assert_eq!(frame["level"], 3);
        assert_eq!(frame["decision_hash"], "a".repeat(64));
        // It must parse as the contract's frame, or the gateway drops it.
        let parsed = crate::edge::parse_frame(&frame.to_string()).expect("contract shape");
        assert!(matches!(
            parsed,
            crate::contracts::EdgeFrame::ApprovalRequest(_)
        ));
    }

    #[test]
    fn an_approval_result_keeps_its_reference_as_received() {
        let text = serde_json::json!({
            "v": 1, "t": "approval_result", "seq": 9, "job_id": "ej_0000000a",
            "decision": "approved", "decision_hash": "b".repeat(64),
        })
        .to_string();
        let inbound = crate::edge::parse_inbound(&text).unwrap();
        let (job_id, answer) = answer_from(&inbound).unwrap();
        assert_eq!(job_id, "ej_0000000a");
        assert_eq!(answer.decision, Verdict::Approved);
        assert_eq!(
            answer.decision_hash.as_deref(),
            Some("b".repeat(64).as_str())
        );
        assert!(answer.approval_ref.is_none(), "absent stays absent");
    }
}
