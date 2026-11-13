//! Machine approvals (spec mcp-enablement R-13): the machine asks, the core
//! decides, the gateway only relays.
//!
//! | Call | Answers |
//! |---|---|
//! | [`CoreClient::request_approval`] | `approval_request` from the machine → `approved` / `rejected` now, or `pending` (a person must decide) |
//! | [`CoreClient::approval_result`] | ONE decided, not-yet-delivered result for this machine, with the `seq` it travels under |
//!
//! The gateway holds no approval state: a `pending` request is answered later,
//! on the outbox tick, from what the core reports as decided — on whichever pod
//! holds the machine's socket at that moment.
//!
//! The signed `approval_ref` is checked against the contract here
//! ([`EdgeWriteApprovalRef`], `deny_unknown_fields`) but forwarded **as the
//! core wrote it**: the host verifies an Ed25519 signature over the canonical
//! JSON of what it receives, so a re-encoded timestamp or a dropped `null` on
//! the way through would turn a valid approval into `write_ref_invalid`.

use chrono::{DateTime, Utc};
use serde::Deserialize;

use super::{CoreClient, CoreError, LeaseRequest};
use crate::contracts::{
    EdgeFrameApprovalRequest, EdgeFrameApprovalResultDecision, EdgeFrameApprovalResultJobId,
    EdgeJobSha256Hex, EdgeWriteApprovalRef,
};

/// `reason` of the fail-closed answer the gateway gives when it could not get a
/// decision from the core at all. A named code, not prose: the host degrades
/// the job with a reason a person can act on, and never proceeds.
pub const REASON_CORE_UNAVAILABLE: &str = "core_unavailable";

/// The server-signed write approval, both as the contract type (proof that it
/// is well-formed) and as the exact JSON the core sent (what is forwarded).
#[derive(Debug, Clone)]
pub struct SignedApprovalRef {
    pub contract: EdgeWriteApprovalRef,
    pub raw: serde_json::Value,
}

/// A decision, ready to travel to the machine as `approval_result`.
#[derive(Debug, Clone)]
pub struct ApprovalDecision {
    pub job_id: EdgeFrameApprovalResultJobId,
    pub decision: EdgeFrameApprovalResultDecision,
    pub approval_ref: Option<SignedApprovalRef>,
    pub reason: Option<String>,
    pub decided_by: Option<String>,
    pub decided_at: Option<DateTime<Utc>>,
    /// `edge_write_confirmations.confirmation_id` — travels as `human_task_id`.
    pub human_task_id: Option<String>,
    pub decision_hash: Option<EdgeJobSha256Hex>,
}

impl ApprovalDecision {
    /// The answer when the core could not be asked: rejected, never approved,
    /// with the request's hash echoed (the host refuses a result whose hash
    /// does not match the request it raised, a rejection included).
    pub fn fail_closed(
        job_id: EdgeFrameApprovalResultJobId,
        decision_hash: Option<EdgeJobSha256Hex>,
    ) -> Self {
        Self {
            job_id,
            decision: EdgeFrameApprovalResultDecision::Rejected,
            approval_ref: None,
            reason: Some(REASON_CORE_UNAVAILABLE.to_owned()),
            decided_by: None,
            decided_at: Some(Utc::now()),
            human_task_id: None,
            decision_hash,
        }
    }
}

/// What the core said about an `approval_request`.
#[derive(Debug, Clone)]
pub enum ApprovalAnswer {
    /// Decided now (a standing approval, or a refusal): answer immediately.
    Decided(Box<ApprovalDecision>),
    /// A person must decide; the result arrives through
    /// [`CoreClient::approval_result`]. Nothing is sent now.
    Pending,
}

/// A decided result together with the server→machine `seq` the core assigned.
#[derive(Debug, Clone)]
pub struct SequencedApproval {
    pub seq: u64,
    pub decision: ApprovalDecision,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
enum RequestVerdict {
    Approved,
    Rejected,
    Pending,
}

/// The members a decision carries, in both replies.
#[derive(Debug, Deserialize)]
struct DecisionFields {
    #[serde(default)]
    approval_ref: Option<serde_json::Value>,
    #[serde(default)]
    reason: Option<String>,
    #[serde(default)]
    decided_by: Option<String>,
    #[serde(default)]
    decided_at: Option<DateTime<Utc>>,
    #[serde(default)]
    confirmation_id: Option<String>,
    #[serde(default)]
    decision_hash: Option<EdgeJobSha256Hex>,
}

#[derive(Debug, Deserialize)]
struct RequestReply {
    decision: RequestVerdict,
    #[serde(flatten)]
    fields: DecisionFields,
}

#[derive(Debug, Deserialize)]
struct DeliveredResult {
    job_id: EdgeFrameApprovalResultJobId,
    decision: EdgeFrameApprovalResultDecision,
    #[serde(flatten)]
    fields: DecisionFields,
}

#[derive(Debug, Deserialize)]
struct ResultReply {
    #[serde(default)]
    result: Option<DeliveredResult>,
    #[serde(default)]
    seq: Option<u64>,
}

impl CoreClient {
    /// Hand the machine's `approval_request` to the core.
    ///
    /// The body is the frame minus its envelope (`v`, `t`, `seq`): the
    /// machine→server `seq` is the host's journal mark, not part of the
    /// request. A reply this build cannot read is an error, so the caller
    /// fails closed rather than guessing a decision.
    pub async fn request_approval(
        &self,
        device_id: &str,
        request: &EdgeFrameApprovalRequest,
    ) -> Result<ApprovalAnswer, CoreError> {
        let op = "approval_request";
        let mut body = serde_json::to_value(request).map_err(|error| CoreError::Shape {
            op,
            detail: error.to_string(),
        })?;
        if let Some(members) = body.as_object_mut() {
            for envelope in ["v", "t", "seq"] {
                members.remove(envelope);
            }
        }
        let url = format!("{}/internal/edge/devices/{device_id}/approvals", self.base);
        let reply: RequestReply = self.send(op, self.http.post(url).json(&body)).await?;
        let decision = match reply.decision {
            RequestVerdict::Pending => return Ok(ApprovalAnswer::Pending),
            RequestVerdict::Approved => EdgeFrameApprovalResultDecision::Approved,
            RequestVerdict::Rejected => EdgeFrameApprovalResultDecision::Rejected,
        };
        let job_id = request
            .job_id
            .parse()
            .map_err(|_| shape(op, "the request's job id is not a result job id"))?;
        Ok(ApprovalAnswer::Decided(Box::new(decided(
            op,
            job_id,
            decision,
            reply.fields,
        )?)))
    }

    /// One decided result the machine has not been sent yet, if any.
    ///
    /// Same lease body as [`CoreClient::lease`]: only the pod holding this
    /// machine's lease is handed its results. The core has already numbered
    /// the result and marked it delivered, so a result without a `seq` is an
    /// error here — numbering it locally is the D-6 bug.
    pub async fn approval_result(
        &self,
        device_id: &str,
        lease_id: &str,
    ) -> Result<Option<SequencedApproval>, CoreError> {
        let op = "approval_results";
        let url = format!(
            "{}/internal/edge/devices/{device_id}/approval-results",
            self.base
        );
        let request = self.http.post(url).json(&LeaseRequest {
            lease_id,
            lease_pod: &self.pod,
        });
        let reply: ResultReply = self.send(op, request).await?;
        let Some(result) = reply.result else {
            return Ok(None);
        };
        let seq = reply
            .seq
            .ok_or_else(|| shape(op, "a decided result arrived without a `seq`"))?;
        Ok(Some(SequencedApproval {
            seq,
            decision: decided(op, result.job_id, result.decision, result.fields)?,
        }))
    }
}

fn decided(
    op: &'static str,
    job_id: EdgeFrameApprovalResultJobId,
    decision: EdgeFrameApprovalResultDecision,
    fields: DecisionFields,
) -> Result<ApprovalDecision, CoreError> {
    let approval_ref = fields
        .approval_ref
        .filter(|raw| !raw.is_null())
        .map(|raw| {
            serde_json::from_value::<EdgeWriteApprovalRef>(raw.clone())
                .map(|contract| SignedApprovalRef { contract, raw })
                // The category only: a serde message quotes the offending value,
                // and this detail reaches a log line (review Pass 2).
                .map_err(|error| shape(op, &format!("approval_ref: {:?}", error.classify())))
        })
        .transpose()?;
    Ok(ApprovalDecision {
        job_id,
        decision,
        approval_ref,
        reason: fields.reason,
        decided_by: fields.decided_by,
        decided_at: fields.decided_at,
        human_task_id: fields.confirmation_id,
        decision_hash: fields.decision_hash,
    })
}

fn shape(op: &'static str, detail: &str) -> CoreError {
    CoreError::Shape {
        op,
        detail: detail.to_owned(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A decision the contract does not name (`maybe`) is not a decision: the
    /// reply fails to parse, so the caller answers fail-closed.
    #[test]
    fn an_unknown_verdict_is_not_read_as_a_decision() {
        assert!(serde_json::from_str::<RequestReply>(r#"{"decision":"maybe"}"#).is_err());
        assert!(serde_json::from_str::<RequestReply>(r#"{"approval_ref":null}"#).is_err());
        let pending: RequestReply =
            serde_json::from_str(r#"{"decision":"pending","approval_ref":null,"reason":null}"#)
                .expect("pending must parse");
        assert!(matches!(pending.decision, RequestVerdict::Pending));
    }

    /// `expired` is only ever a delivered result, never an immediate answer.
    #[test]
    fn a_delivered_result_may_be_expired_and_an_empty_one_is_nothing() {
        let empty: ResultReply = serde_json::from_str(r#"{"result":null}"#).expect("parse");
        assert!(empty.result.is_none());
        let expired: ResultReply = serde_json::from_str(
            r#"{"seq":7,"result":{"job_id":"ej_0123456789abcdef","decision":"expired",
                "approval_ref":null,"reason":"write_confirm_timeout","decided_by":null,
                "decided_at":null,"decision_hash":null,"confirmation_id":null}}"#,
        )
        .expect("parse");
        let result = expired.result.expect("a result");
        assert_eq!(result.decision, EdgeFrameApprovalResultDecision::Expired);
        assert_eq!(expired.seq, Some(7));
    }

    /// A reference the contract does not describe is refused at the boundary,
    /// not forwarded to a host that would refuse the approval anyway.
    #[test]
    fn a_malformed_reference_is_a_shape_error() {
        let fields = DecisionFields {
            approval_ref: Some(serde_json::json!({"v": 1, "approval_id": "nope"})),
            reason: None,
            decided_by: None,
            decided_at: None,
            confirmation_id: None,
            decision_hash: None,
        };
        let outcome = decided(
            "approval_request",
            "ej_0123456789abcdef".parse().expect("a job id"),
            EdgeFrameApprovalResultDecision::Approved,
            fields,
        );
        assert!(matches!(outcome, Err(CoreError::Shape { .. })));
    }

    /// Review Pass 2: the shape error names the category, never the value.
    #[test]
    fn a_malformed_reference_never_echoes_its_value() {
        let fields = DecisionFields {
            approval_ref: Some(serde_json::json!({"v": 1, "approval_id": "secret-ref-value"})),
            reason: None,
            decided_by: None,
            decided_at: None,
            confirmation_id: None,
            decision_hash: None,
        };
        let job_id = "ej_0123456789abcdef".parse().expect("a job id");
        let Err(CoreError::Shape { detail, .. }) = decided(
            "approval_request",
            job_id,
            EdgeFrameApprovalResultDecision::Approved,
            fields,
        ) else {
            panic!("a shape error");
        };
        assert!(!detail.contains("secret-ref-value"), "{detail}");
    }
}
