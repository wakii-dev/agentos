//! Every frame this service sends, built from the generated contract types.

use axum::extract::ws::{CloseFrame, Message};
use chrono::Utc;
use futures_util::SinkExt;
use serde::Serialize;

use crate::contracts::{
    EdgeFrame, EdgeFrameAck, EdgeFrameAckT, EdgeFrameApprovalResult, EdgeFrameApprovalResultT,
    EdgeFrameChallenge, EdgeFrameChallengeT, EdgeFrameHello, EdgeFrameHelloT, EdgeFrameJob,
    EdgeFrameJobT, EdgeFramePolicyPack, EdgeFramePolicyPackT, EdgeFrameRevoke, EdgeFrameRevokeT,
    EdgeFrameSeq, EdgeFrameVersion, EdgeJob, PolicyPack,
};
use crate::core::ApprovalDecision;

use super::*;

pub(crate) fn version() -> Result<EdgeFrameVersion, ChannelError> {
    EdgeFrameVersion::try_from(PROTOCOL_VERSION)
        .map_err(|error| ChannelError::Protocol(error.to_string()))
}

pub(crate) fn challenge_frame(nonce: &str, lease_hint: &str) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Challenge(EdgeFrameChallenge {
        v: version()?,
        t: EdgeFrameChallengeT::Challenge,
        nonce: nonce
            .parse()
            .map_err(|_| ChannelError::Protocol("minted an invalid nonce".to_owned()))?,
        lease_hint: Some(lease_hint.to_owned()),
    }))
}

pub(crate) fn hello_frame(
    lease_id: &str,
    policy_pack: Option<PolicyPack>,
    resume_from: u64,
) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Hello(EdgeFrameHello {
        v: version()?,
        t: EdgeFrameHelloT::Hello,
        lease_id: lease_id
            .parse()
            .map_err(|_| ChannelError::Protocol("minted an invalid lease id".to_owned()))?,
        // The pack the core published for this machine, signed by the Edge
        // signing key and verified by the host against the key pinned at
        // pairing. `None` is the fail-closed value — the machine denies every
        // job — and is what a machine with no published policy must receive:
        // the gateway has no key and so cannot invent one.
        policy_pack,
        // Where the core says the machine→server stream resumes — never a
        // constant: a hard-coded 0 told the host to re-send everything (D-6).
        resume_from: Some(EdgeFrameSeq(resume_from)),
        server_time: Some(Utc::now()),
    }))
}

/// A frame on its way to the machine.
///
/// Almost always a contract frame. The exception is an `approval_result` that
/// carries a signed `approval_ref`: the frame is still built from the contract
/// types (so it cannot be malformed), but the reference is spliced back in
/// exactly as the core wrote it, because the host verifies a signature over
/// the canonical JSON of what it RECEIVES. Re-encoding it through the
/// generated type drops a `"standing_id": null` and may re-render a timestamp
/// (`.123000Z` → `.123Z`) — either turns a valid approval into
/// `write_ref_invalid`.
#[derive(Debug, Serialize)]
#[serde(untagged)]
pub(crate) enum Outbound {
    Frame(Box<EdgeFrame>),
    Signed(serde_json::Value),
}

impl From<EdgeFrame> for Outbound {
    fn from(frame: EdgeFrame) -> Self {
        Self::Frame(Box::new(frame))
    }
}

/// `approval_result` for a decision the core made (or the fail-closed
/// rejection when it could not be asked — [`ApprovalDecision::fail_closed`]).
///
/// `seq` is a number the core issued (`…/seq`, or the one `…/approval-results`
/// returned with the result): the sequence is per machine, not per connection.
pub(crate) fn approval_result_frame(
    seq: u64,
    decision: ApprovalDecision,
) -> Result<Outbound, ChannelError> {
    let (contract_ref, raw_ref) = match decision.approval_ref {
        Some(signed) => (Some(signed.contract), Some(signed.raw)),
        None => (None, None),
    };
    let frame = EdgeFrame::ApprovalResult(EdgeFrameApprovalResult {
        v: version()?,
        t: EdgeFrameApprovalResultT::ApprovalResult,
        seq: EdgeFrameSeq(seq),
        job_id: decision.job_id,
        decision: decision.decision,
        approval_ref: contract_ref,
        decided_by: decision.decided_by,
        decided_at: decision.decided_at,
        human_task_id: decision.human_task_id,
        // Echoed back: the host refuses a result whose hash does not match the
        // request it raised, and a rejection is no exception.
        decision_hash: decision.decision_hash,
        reason: decision.reason,
    });
    let Some(raw_ref) = raw_ref else {
        return Ok(frame.into());
    };
    let mut wire =
        serde_json::to_value(&frame).map_err(|error| ChannelError::Protocol(error.to_string()))?;
    let Some(members) = wire.as_object_mut() else {
        return Err(ChannelError::Protocol(
            "an approval result did not serialise to an object".to_owned(),
        ));
    };
    members.insert("approval_ref".to_owned(), raw_ref);
    Ok(Outbound::Signed(wire))
}

pub(crate) fn job_frame(seq: u64, job: EdgeJob) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Job(EdgeFrameJob {
        v: version()?,
        t: EdgeFrameJobT::Job,
        seq: EdgeFrameSeq(seq),
        job,
        evidence_manifest: None,
    }))
}

pub(crate) fn policy_pack_frame(seq: u64, pack: PolicyPack) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::PolicyPack(EdgeFramePolicyPack {
        v: version()?,
        t: EdgeFramePolicyPackT::PolicyPack,
        seq: EdgeFrameSeq(seq),
        // Whole, as published: the host verifies the signature over it.
        policy_pack: pack,
    }))
}

/// `ack{seq}` for a machine→server frame the core has ruled on.
pub(crate) fn ack_frame(seq: u64, job_id: Option<&str>) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Ack(EdgeFrameAck {
        v: version()?,
        t: EdgeFrameAckT::Ack,
        seq: EdgeFrameSeq(seq),
        job_id: job_id
            .map(str::parse)
            .transpose()
            .map_err(|_| ChannelError::Protocol("invalid job id".to_owned()))?,
    }))
}

pub(crate) fn revoke_frame(device_id: &str, kid: &str) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Revoke(EdgeFrameRevoke {
        v: version()?,
        t: EdgeFrameRevokeT::Revoke,
        device_id: device_id
            .parse()
            .map_err(|_| ChannelError::Protocol("invalid device id".to_owned()))?,
        // Never empty: the machine keys its secret wipe on this value.
        kid: (if kid.is_empty() { "unknown" } else { kid })
            .parse()
            .map_err(|_| ChannelError::Protocol("invalid credential id".to_owned()))?,
        reason: Some("device revoked".to_owned()),
    }))
}

pub(super) async fn send(
    sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
    frame: impl Into<Outbound>,
) -> Result<(), ChannelError> {
    let text = serde_json::to_string(&frame.into())
        .map_err(|error| ChannelError::Protocol(error.to_string()))?;
    sink.send(Message::Text(text.into()))
        .await
        .map_err(|error| ChannelError::Protocol(error.to_string()))
}

/// Say why, then hang up. Best-effort: a socket that is already gone cannot be
/// told anything, and that is not a new failure to report.
pub(super) async fn close(
    sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
    error: &ChannelError,
) {
    let (code, label) = error.close();
    let _ = sink
        .send(Message::Close(Some(CloseFrame {
            code,
            reason: label.into(),
        })))
        .await;
    let _ = sink.close().await;
}

pub(super) fn frame_name(frame: &EdgeFrame) -> &'static str {
    match frame {
        EdgeFrame::Challenge(_) => "challenge",
        EdgeFrame::Auth(_) => "auth",
        EdgeFrame::Hello(_) => "hello",
        EdgeFrame::Job(_) => "job",
        EdgeFrame::Ack(_) => "ack",
        EdgeFrame::Heartbeat(_) => "heartbeat",
        EdgeFrame::PolicyPack(_) => "policy_pack",
        EdgeFrame::ApprovalRequest(_) => "approval_request",
        EdgeFrame::ApprovalResult(_) => "approval_result",
        EdgeFrame::Revoke(_) => "revoke",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Every frame this service sends must round-trip through the published
    /// contract — that is what lets the Cowork host parse it with generated
    /// types instead of a hand-written struct.
    #[test]
    fn every_outbound_frame_round_trips_through_the_contract() {
        let frames = [
            challenge_frame("nonce-0123456789abcdef", "lease_abc").expect("challenge"),
            hello_frame("lease_abc", None, 0).expect("hello"),
            revoke_frame("dev_0123456789abcdef", "fp_0123").expect("revoke"),
            ack_frame(5, Some("ej_0123456789abcdef")).expect("ack"),
            policy_pack_frame(
                6,
                serde_json::from_value(policy_pack_fixture()).expect("a valid pack"),
            )
            .expect("policy_pack"),
        ];
        for frame in frames {
            let text = serde_json::to_string(&frame).expect("must serialise");
            let parsed: EdgeFrame =
                serde_json::from_str(&text).expect("must parse back as a contract frame");
            assert_eq!(frame_name(&parsed), frame_name(&frame), "{text}");
        }
    }

    #[test]
    fn the_challenge_binds_the_lease_hint_so_a_proof_cannot_be_replayed() {
        let frame = challenge_frame("nonce-0123456789abcdef", "lease_abc").expect("challenge");
        let text = serde_json::to_string(&frame).expect("must serialise");
        assert!(text.contains("\"lease_hint\":\"lease_abc\""), "{text}");
        assert!(text.contains("\"t\":\"challenge\""), "{text}");
        assert!(text.contains("\"v\":1"), "{text}");
    }

    /// `hello.resume_from` is the core's answer, never a constant (D-6).
    #[test]
    fn hello_resumes_from_the_value_the_core_gave() {
        let value = serde_json::to_value(hello_frame("lease_abc", None, 9).expect("hello"))
            .expect("must serialise");
        assert_eq!(value["resume_from"], 9, "{value}");
    }

    /// The host acks frame N and the push carries the pack whole and numbered.
    #[test]
    fn an_ack_names_the_frame_and_a_policy_push_carries_the_whole_pack() {
        let ack = serde_json::to_value(ack_frame(5, Some("ej_0123456789abcdef")).expect("ack"))
            .expect("must serialise");
        assert_eq!(ack["t"], "ack");
        assert_eq!(ack["seq"], 5);
        assert_eq!(ack["job_id"], "ej_0123456789abcdef");

        let pack = serde_json::from_value(policy_pack_fixture()).expect("a valid pack");
        let push = serde_json::to_value(policy_pack_frame(6, pack).expect("push"))
            .expect("must serialise");
        assert_eq!(push["t"], "policy_pack");
        assert_eq!(push["seq"], 6);
        assert_eq!(push["policy_pack"], policy_pack_fixture());
    }

    /// `null` is the fail-closed value: the machine denies every job until a
    /// signed pack arrives.
    #[test]
    fn hello_ships_no_policy_pack_rather_than_an_empty_one() {
        let frame = hello_frame("lease_abc", None, 0).expect("hello");
        let value = serde_json::to_value(&frame).expect("must serialise");
        assert!(value.get("policy_pack").is_none(), "{value}");
    }

    /// A pack the core published must travel **whole** in `hello`: the host
    /// verifies the signature over the canonical JSON, so a field the gateway
    /// re-shaped or dropped would fail verification and deny every job.
    #[test]
    fn hello_carries_the_published_pack_byte_for_byte() {
        let pack: PolicyPack = serde_json::from_value(policy_pack_fixture())
            .expect("the fixture must be a valid pack");

        let frame = hello_frame("lease_abc", Some(pack), 0).expect("hello");
        let value = serde_json::to_value(&frame).expect("must serialise");
        let shipped = value.get("policy_pack").expect("the pack must travel");

        assert_eq!(shipped, &policy_pack_fixture());
    }

    /// The core could not be asked: the machine still gets an answer —
    /// rejected, named, numbered, hash echoed — never silence and never a
    /// guessed approval.
    #[test]
    fn the_fail_closed_answer_is_a_named_rejection_with_the_hash_echoed() {
        let hash = "a".repeat(64);
        let decision = ApprovalDecision::fail_closed(
            "ej_0123456789abcdef".parse().expect("a job id"),
            Some(hash.parse().expect("a hash")),
        );
        let wire = approval_result_frame(9, decision).expect("approval_result");
        let value = serde_json::to_value(&wire).expect("must serialise");

        assert_eq!(value["t"], "approval_result");
        assert_eq!(value["decision"], "rejected");
        assert_eq!(value["reason"], crate::core::REASON_CORE_UNAVAILABLE);
        assert_eq!(value["seq"], 9);
        assert_eq!(value["decision_hash"], hash.as_str());
        assert!(value.get("approval_ref").is_none(), "{value}");
        // It is a contract frame, not a bespoke body.
        let parsed: EdgeFrame = serde_json::from_value(value).expect("must parse back");
        assert_eq!(frame_name(&parsed), "approval_result");
    }

    /// The signed reference reaches the machine exactly as the core wrote it.
    /// Red if the builder ships the re-encoded contract type instead: the
    /// `null` member and the six-digit fraction below would not survive, and
    /// the host's signature check over the canonical JSON would fail.
    #[test]
    fn a_signed_reference_travels_byte_for_byte() {
        let raw = signed_ref_fixture();
        let decision = ApprovalDecision {
            job_id: "ej_0123456789abcdef".parse().expect("a job id"),
            decision: crate::contracts::EdgeFrameApprovalResultDecision::Approved,
            approval_ref: Some(crate::core::SignedApprovalRef {
                contract: serde_json::from_value(raw.clone()).expect("a valid ref"),
                raw: raw.clone(),
            }),
            reason: None,
            decided_by: Some("finance.lead".to_owned()),
            decided_at: None,
            human_task_id: Some("dwc_0123456789abcdef".to_owned()),
            decision_hash: None,
        };
        let text = serde_json::to_string(&approval_result_frame(12, decision).expect("frame"))
            .expect("must serialise");
        let value: serde_json::Value = serde_json::from_str(&text).expect("JSON");

        assert_eq!(value["approval_ref"], raw);
        assert!(text.contains("\"standing_id\":null"), "{text}");
        assert!(text.contains("06:00:00.123000Z"), "{text}");
        assert_eq!(value["decision"], "approved");
        assert_eq!(value["human_task_id"], "dwc_0123456789abcdef");
        assert_eq!(value["seq"], 12);
        let parsed: EdgeFrame = serde_json::from_str(&text).expect("must parse back");
        assert_eq!(frame_name(&parsed), "approval_result");
    }

    /// A reference shaped the way the Python side writes it: `standing_id`
    /// present but null, microsecond timestamps.
    fn signed_ref_fixture() -> serde_json::Value {
        serde_json::json!({
            "v": 1,
            "approval_id": "dwc_0123456789abcdef",
            "tenant_id": "fptshop",
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "gui-bieu-mau",
            "device_id": "dev_0123456789abcdef",
            "level": 3,
            "summary_hash": "b".repeat(64),
            "mode": "manual",
            "standing_id": null,
            "issued_at": "2026-10-21T06:00:00.123000Z",
            "expires_at": "2026-10-21T06:10:00.123000Z",
            "signature": {"alg": "Ed25519", "kid": "edge-1", "sig": "c2ln"}
        })
    }

    /// Minimal but schema-valid pack: every required member, nothing more.
    fn policy_pack_fixture() -> serde_json::Value {
        serde_json::json!({
            "policy_version": 1,
            "issued_at": "2026-10-17T00:00:00Z",
            "expires_at": "2026-10-18T00:00:00Z",
            "tenant_id": "fptshop",
            "scope": {"user_sub": "finance.lead", "device_id": "dev_0123456789abcdef"},
            "grants": [],
            "allowlist": {"origins": ["https://example.gov.vn"], "apps": []},
            "max_level": 2,
            "approval": {
                "write_effects": "ask",
                "allow_vision_fallback": false,
                "overlay_timeout_s": 120
            },
            "rules": [],
            "signature": {"alg": "Ed25519", "kid": "edge-1", "sig": "c2ln"}
        })
    }

    #[test]
    fn a_revoke_frame_always_names_a_credential() {
        let frame = revoke_frame("dev_0123456789abcdef", "").expect("revoke");
        let text = serde_json::to_string(&frame).expect("must serialise");
        assert!(text.contains("\"kid\":\"unknown\""), "{text}");
    }

    #[test]
    fn a_malformed_device_id_cannot_be_put_into_a_frame() {
        assert!(revoke_frame("not-a-device", "fp").is_err());
    }

    /// A job body is the generated type, so the field set is the contract's.
    #[test]
    fn a_job_frame_carries_the_contract_job_body_unchanged() {
        let job: EdgeJob = serde_json::from_value(serde_json::json!({
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "tai-bang-ke",
            "kind": "replay_web",
            "payload": {"recording_id": "rec_demo"},
            "status": "leased",
            "timeout_at": "2026-10-18T06:00:00Z"
        }))
        .expect("the fixture must be a valid job");

        let frame = job_frame(7, job).expect("job frame");
        let text = serde_json::to_string(&frame).expect("must serialise");

        assert!(text.contains("\"seq\":7"), "{text}");
        assert!(
            text.contains("\"job_id\":\"ej_0123456789abcdef\""),
            "{text}"
        );
        let parsed: EdgeFrame = serde_json::from_str(&text).expect("must parse back");
        assert_eq!(frame_name(&parsed), "job");
    }

    /// The reason `jobs.to_wire` exists on the Python side: the generated job
    /// type is `deny_unknown_fields`, so a row carrying server-only columns
    /// cannot be forwarded at all.
    #[test]
    fn a_job_with_a_server_only_column_is_refused_at_the_boundary() {
        let outcome = serde_json::from_value::<EdgeJob>(serde_json::json!({
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "s1",
            "kind": "replay_web",
            "payload": {},
            "status": "queued",
            "timeout_at": "2026-10-18T06:00:00Z",
            "lease_pod": "agentos-edge-gateway-0"
        }));
        assert!(outcome.is_err(), "lease_pod must not be accepted");
    }

    #[test]
    fn a_job_kind_outside_the_contract_is_refused() {
        // `op` was removed on purpose: there is no interpreter on a user's
        // machine (B 2026-10-14 §3).
        let outcome = serde_json::from_value::<EdgeJob>(serde_json::json!({
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "s1",
            "kind": "op",
            "payload": {},
            "status": "queued",
            "timeout_at": "2026-10-18T06:00:00Z"
        }));
        assert!(outcome.is_err(), "`op` must not be a job kind");
    }
}
