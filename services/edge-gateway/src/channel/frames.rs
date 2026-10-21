//! Every frame this service sends, built from the generated contract types.

use axum::extract::ws::{CloseFrame, Message};
use chrono::Utc;
use futures_util::SinkExt;

use crate::contracts::{
    EdgeFrame, EdgeFrameAck, EdgeFrameAckT, EdgeFrameApprovalResult,
    EdgeFrameApprovalResultDecision, EdgeFrameApprovalResultT, EdgeFrameChallenge,
    EdgeFrameChallengeT, EdgeFrameHello, EdgeFrameHelloT, EdgeFrameJob, EdgeFrameJobT,
    EdgeFramePolicyPack, EdgeFramePolicyPackT, EdgeFrameRevoke, EdgeFrameRevokeT, EdgeFrameSeq,
    EdgeFrameVersion, EdgeJob, PolicyPack,
};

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

/// `approval_result{rejected}` for a job whose enforcer asked for a person.
///
/// `seq` is filled in by the caller ([`with_seq`]) with a number the core
/// issued (`POST /internal/edge/devices/{id}/seq`): the sequence is per machine,
/// not per connection.
pub(crate) fn approval_rejected_frame(
    job_id: &str,
    decision_hash: Option<String>,
) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::ApprovalResult(EdgeFrameApprovalResult {
        v: version()?,
        t: EdgeFrameApprovalResultT::ApprovalResult,
        seq: EdgeFrameSeq(0),
        job_id: job_id
            .parse()
            .map_err(|_| ChannelError::Protocol("invalid job id".to_owned()))?,
        decision: EdgeFrameApprovalResultDecision::Rejected,
        decided_by: None,
        decided_at: Some(Utc::now()),
        human_task_id: None,
        // Echoed back: the host refuses a result whose hash does not match the
        // request it raised, and a rejection is no exception.
        decision_hash: decision_hash.and_then(|hash| hash.parse().ok()),
        reason: Some(
            "Chưa bật duyệt trên máy cho bước này — hãy chạy lại sau khi được cấp quyền."
                .to_owned(),
        ),
    }))
}

/// Stamp a core-issued sequence onto an outbound frame.
///
/// Only the frames that carry a `seq` are touched; `challenge`, `hello` and
/// `revoke` have none in the contract, so this is a no-op for them rather than
/// a panic or a silently-dropped field.
pub(crate) fn with_seq(frame: EdgeFrame, seq: u64) -> EdgeFrame {
    match frame {
        EdgeFrame::ApprovalResult(mut result) => {
            result.seq = EdgeFrameSeq(seq);
            EdgeFrame::ApprovalResult(result)
        }
        EdgeFrame::Job(mut job) => {
            job.seq = EdgeFrameSeq(seq);
            EdgeFrame::Job(job)
        }
        other => other,
    }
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
    frame: EdgeFrame,
) -> Result<(), ChannelError> {
    let text =
        serde_json::to_string(&frame).map_err(|error| ChannelError::Protocol(error.to_string()))?;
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

    /// The enforcer asking for a person is answered, not ignored and not fatal:
    /// a silent gateway leaves the host waiting forever, and closing the socket
    /// would lose the channel over a frame the contract explicitly allows.
    #[test]
    fn an_approval_request_is_answered_with_a_rejection_and_the_hash_is_echoed() {
        let hash = "a".repeat(64);
        let frame = approval_rejected_frame("ej_0123456789abcdef", Some(hash.clone()))
            .expect("approval_result");
        let stamped = with_seq(frame, 9);
        let text = serde_json::to_string(&stamped).expect("must serialise");

        assert!(text.contains("\"t\":\"approval_result\""), "{text}");
        assert!(text.contains("\"decision\":\"rejected\""), "{text}");
        assert!(text.contains("\"seq\":9"), "{text}");
        assert!(
            text.contains(&format!("\"decision_hash\":\"{hash}\"")),
            "{text}"
        );
        // It is a contract frame, not a bespoke body.
        let parsed: EdgeFrame = serde_json::from_str(&text).expect("must parse back");
        assert_eq!(frame_name(&parsed), "approval_result");
    }

    /// A frame with no `seq` in the contract must pass through untouched rather
    /// than gaining a field the schema forbids.
    #[test]
    fn stamping_a_sequence_leaves_a_frame_that_has_none_alone() {
        let hello = hello_frame("lease_abc", None, 0).expect("hello");
        let before = serde_json::to_string(&hello).expect("must serialise");

        let after = serde_json::to_string(&with_seq(hello, 7)).expect("must serialise");

        assert_eq!(before, after);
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
