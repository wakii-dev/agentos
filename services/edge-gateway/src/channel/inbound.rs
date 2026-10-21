//! Machine → server: reports, acks, heartbeats, approval requests.

use tracing::{info, warn};

use crate::contracts::{EdgeFrame, EdgeFrameApprovalRequest, EdgeFrameApprovalResultDecision};
use crate::core::{ApprovalAnswer, ApprovalDecision, DeviceRecord, JobReport};

use super::frames::*;
use super::*;

impl Channel {
    /// One inbound frame, and the reply it deserves (if any).
    ///
    /// A `job` frame is a report, answered with `ack{seq}` once the core has
    /// ruled on it (M4) — the host keeps the report journalled until then. A
    /// core that fails on a report is logged and counted but does NOT end the
    /// socket (M8): the report stays in the host's journal and is re-sent on the
    /// next attach. An `ack` is forwarded to the core so the job it names is no
    /// longer re-delivered on resume. A `heartbeat` is liveness. An
    /// `approval_request` is the local enforcer asking for a person — see
    /// [`Self::forward_approval_request`].
    ///
    /// Anything the server has no business receiving (`challenge`, `hello`,
    /// `revoke`, a policy push) is a protocol error, not something to
    /// half-apply.
    pub(super) async fn handle_frame(
        &self,
        text: &str,
        device: &DeviceRecord,
    ) -> Result<Option<Outbound>, ChannelError> {
        let frame: EdgeFrame = serde_json::from_str(text)
            .map_err(|error| ChannelError::Protocol(error.to_string()))?;
        match frame {
            EdgeFrame::Job(reported) => {
                let job = reported.job;
                let job_id = job.job_id.to_string();
                let status = job.status.to_string();
                let report = JobReport {
                    device_id: device.device_id.clone(),
                    status: status.clone(),
                    seq: Some(*reported.seq),
                    result_ref: job
                        .result_ref
                        .as_ref()
                        .and_then(|value| serde_json::to_value(value).ok()),
                    error: job.error.clone(),
                    degrade_reason: job.degrade_reason.clone(),
                    policy_version: job.policy_version.map(|value| value.get() as i64),
                    decision_hash: job.decision_hash.as_ref().map(|hash| hash.to_string()),
                };
                match self.core.report(&job_id, &report).await {
                    // Accepted, a duplicate, or refused as stale/terminal: in
                    // every case the core has decided, and re-sending will not
                    // change its answer — so the host may drop its journal.
                    Ok(_) => {
                        self.metrics.record_job_event(&status);
                        Ok(Some(ack_frame(*reported.seq, Some(&job_id))?.into()))
                    }
                    Err(error) => {
                        self.metrics.record_job_event("report_error");
                        warn!(device_id = %device.device_id, job_id, %error,
                              "core API failed on a job report; keeping the channel, not acking");
                        Ok(None)
                    }
                }
            }
            EdgeFrame::Ack(ack) => {
                if let Err(error) = self.core.ack(&device.device_id, *ack.seq).await {
                    self.metrics.record_job_event("ack_error");
                    warn!(device_id = %device.device_id, seq = *ack.seq, %error,
                          "core API failed on an ack; the job may be re-delivered on resume");
                }
                Ok(None)
            }
            EdgeFrame::Heartbeat(_) => Ok(None),
            EdgeFrame::ApprovalRequest(request) => {
                self.forward_approval_request(&request, device).await
            }
            other => Err(ChannelError::Protocol(format!(
                "a device may not send `{}`",
                frame_name(&other)
            ))),
        }
    }

    /// Spec mcp-enablement R-13: the core decides, the gateway relays.
    ///
    /// * `approved` / `rejected` now ⇒ answered at once (a standing approval
    ///   carries its signed `approval_ref`).
    /// * `pending` ⇒ nothing now: a person decides on the Portal or in
    ///   Cowork, and the result reaches the machine on a later outbox tick
    ///   (`deliver_approval_result`), on whichever pod then holds it.
    /// * The core cannot be asked, or answers something this build cannot
    ///   read ⇒ **fail closed**: `rejected` with reason `core_unavailable`. The
    ///   machine degrades the job to a resolvable state; it never proceeds.
    ///   Staying silent would leave the host waiting for its own timeout, and
    ///   tearing the socket down would lose the channel over a frame the
    ///   contract explicitly allows.
    ///
    /// Either answer travels under a core-issued `seq`; no number ⇒ no frame
    /// (D-6), and the host's approval timeout resolves the job.
    async fn forward_approval_request(
        &self,
        request: &EdgeFrameApprovalRequest,
        device: &DeviceRecord,
    ) -> Result<Option<Outbound>, ChannelError> {
        let job_id = request.job_id.to_string();
        self.metrics.record_job_event("approval_forwarded");
        let decision = match self.core.request_approval(&device.device_id, request).await {
            Ok(ApprovalAnswer::Pending) => {
                self.metrics.record_job_event("approval_pending");
                info!(device_id = %device.device_id, job_id, level = %request.level,
                      "approval pending a person; the result follows on the outbox tick");
                return Ok(None);
            }
            Ok(ApprovalAnswer::Decided(decision)) => *decision,
            Err(error) => {
                self.metrics.record_job_event("approval_core_error");
                warn!(device_id = %device.device_id, job_id, %error,
                      "could not get an approval decision from the core: rejecting (fail closed)");
                ApprovalDecision::fail_closed(
                    job_id
                        .parse()
                        .map_err(|_| ChannelError::Protocol("invalid job id".to_owned()))?,
                    request.decision_hash.clone(),
                )
            }
        };
        let seq = match self.core.next_seq(&device.device_id).await {
            Ok(Some(seq)) => seq,
            Ok(None) => {
                // Same rule as an error: no number ⇒ no frame.
                self.metrics.record_job_event("seq_refused");
                warn!(device_id = %device.device_id, job_id,
                      "the core refused a seq for the approval result; not sent");
                return Ok(None);
            }
            Err(error) => {
                // No number ⇒ no frame: an un-numbered or locally numbered
                // result is what D-6 was.
                self.metrics.record_job_event("seq_error");
                warn!(device_id = %device.device_id, job_id, %error,
                      "could not number the approval result; not sent");
                return Ok(None);
            }
        };
        self.metrics
            .record_job_event(approval_event(decision.decision));
        Ok(Some(approval_result_frame(seq, decision)?))
    }
}

/// The `agentos_edge_jobs_total{event}` label for an answered approval — a
/// bounded set, one per contract decision.
pub(super) fn approval_event(decision: EdgeFrameApprovalResultDecision) -> &'static str {
    match decision {
        EdgeFrameApprovalResultDecision::Approved => "approval_approved",
        EdgeFrameApprovalResultDecision::Rejected => "approval_rejected",
        EdgeFrameApprovalResultDecision::Expired => "approval_expired",
    }
}
