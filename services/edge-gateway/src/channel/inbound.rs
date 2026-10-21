//! Machine → server: reports, acks, heartbeats, approval requests.

use tracing::warn;

use crate::contracts::EdgeFrame;
use crate::core::{DeviceRecord, JobReport};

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
    /// longer re-delivered on resume. A `heartbeat` is liveness. An `approval_request` is the local enforcer asking for a
    /// person — answered, **fail closed**, with `approval_result{rejected}`
    /// until the approval-mirroring task (T-12) can raise a real human task:
    /// the machine then degrades that job to a resolvable state, which a person
    /// can see and act on. Staying silent would leave the host waiting on a
    /// reply that never comes, and tearing the socket down would lose the
    /// channel over a frame the contract explicitly allows.
    ///
    /// Anything the server has no business receiving (`challenge`, `hello`,
    /// `revoke`, a policy push) is a protocol error, not something to
    /// half-apply.
    pub(super) async fn handle_frame(
        &self,
        text: &str,
        device: &DeviceRecord,
    ) -> Result<Option<EdgeFrame>, ChannelError> {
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
                        Ok(Some(ack_frame(*reported.seq, Some(&job_id))?))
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
                let job_id = request.job_id.to_string();
                warn!(
                    device_id = %device.device_id,
                    job_id,
                    level = %request.level,
                    "approval mirroring is not enabled: rejecting (fail closed)"
                );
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
                        // No number ⇒ no frame: an un-numbered or locally
                        // numbered result is what D-6 was. The host's own
                        // approval timeout resolves the job.
                        self.metrics.record_job_event("seq_error");
                        warn!(device_id = %device.device_id, job_id, %error,
                              "could not number the approval result; not sent");
                        return Ok(None);
                    }
                };
                self.metrics.record_job_event("approval_rejected");
                Ok(Some(with_seq(
                    approval_rejected_frame(
                        &job_id,
                        request.decision_hash.as_ref().map(|h| h.to_string()),
                    )?,
                    seq,
                )))
            }
            other => Err(ChannelError::Protocol(format!(
                "a device may not send `{}`",
                frame_name(&other)
            ))),
        }
    }
}
