//! Spec mcp-enablement R-13 at the gateway: a machine's `approval_request` is
//! handed to the core, and what the core decides comes back to the machine as
//! `approval_result` — at once, or on a later outbox tick when a person has to
//! decide first.
//!
//! ```text
//!   host ── approval_request ─► gateway ── POST …/approvals ─► core
//!   host ◄─ approval_result ─── gateway        approved | rejected (now)
//!                                              pending ⇒ nothing now …
//!   host ◄─ approval_result ─── gateway ◄─ POST …/approval-results (tick, core seq)
//! ```
//!
//! Same stub core and WebSocket host as `edge_connect.rs` (`support`), so the
//! bodies on both sides are the documented ones, not a mock of the gateway's own
//! client. The property that matters most is the signed `approval_ref`: the host
//! verifies an Ed25519 signature over the canonical JSON it receives, so the
//! reference must arrive exactly as the core wrote it.

mod support;

use std::sync::atomic::Ordering;
use std::time::Duration;

use futures_util::StreamExt;
use serde_json::{Value, json};
use tokio_tungstenite::tungstenite::Message;

use support::*;

/// `decision_hash` the machine computed over the form summary.
fn summary_hash() -> String {
    "c".repeat(64)
}

/// What the host's enforcer sends before a recorded form submit (L3).
fn approval_request(seq: u64) -> Value {
    json!({
        "v": 1, "t": "approval_request", "seq": seq,
        "job_id": JOB_ID,
        "kind": "replay_web",
        "level": 3,
        "effect": "write",
        "summary": "Gửi biểu mẫu tạo tài khoản",
        "origin": "https://example.gov.vn",
        "decision_hash": summary_hash()
    })
}

/// A signed reference shaped the way the Python side writes it: `standing_id`
/// present but `null`, microsecond timestamps. Both are lost by a re-encode
/// through the generated Rust type, which is what these tests guard.
fn signed_ref() -> Value {
    json!({
        "v": 1,
        "approval_id": "dwc_0123456789abcdef",
        "tenant_id": "fptshop",
        "job_id": JOB_ID,
        "run_id": "run_1",
        "step_id": "gui-bieu-mau",
        "device_id": DEVICE_ID,
        "level": 3,
        "summary_hash": summary_hash(),
        "mode": "manual",
        "standing_id": null,
        "issued_at": "2036-10-21T06:00:00.123000Z",
        "expires_at": "2036-10-21T06:10:00.123000Z",
        "signature": {"alg": "Ed25519", "kid": "edge-1", "sig": "c2lnbmF0dXJl"}
    })
}

fn decided(decision: &str, approval_ref: Value) -> Value {
    json!({
        "job_id": JOB_ID,
        "decision": decision,
        "approval_ref": approval_ref,
        "reason": null,
        "decided_by": OWNER,
        "decided_at": "2036-10-21T06:00:01Z",
        "decision_hash": summary_hash(),
        "confirmation_id": "dwc_0123456789abcdef"
    })
}

/// Every `approval_result` the host receives within `window`.
async fn approval_results_within(socket: &mut Socket, window: Duration) -> Vec<Value> {
    let deadline = tokio::time::Instant::now() + window;
    let mut seen = Vec::new();
    while let Ok(Some(message)) = tokio::time::timeout_at(deadline, socket.next()).await {
        if let Message::Text(text) = message.expect("a readable frame") {
            let frame: Value = serde_json::from_str(&text).expect("JSON");
            if frame["t"] == "approval_result" {
                seen.push(frame);
            }
        }
    }
    seen
}

/// Decided now (a standing approval): answered at once, under a core-issued
/// `seq`, with the signed reference byte for byte and the request handed to
/// the core minus its envelope.
///
/// Red if the gateway goes back to rejecting every request without asking
/// (`decision` is `rejected`, no reference, nothing reached `…/approvals`), or
/// if the reference is re-encoded on the way (the `null` member and the
/// six-digit fractions do not survive).
#[tokio::test]
async fn a_decided_approval_is_answered_at_once_with_the_signed_reference_unchanged() {
    let (core, state) = stub_core().await;
    let mut reply = decided("approved", signed_ref());
    reply.as_object_mut().expect("object").remove("job_id");
    *state.approval_reply.lock().await = Some(reply);
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;

    send_json(&mut socket, approval_request(3)).await;
    let result = next_frame(&mut socket, "approval_result").await;

    assert_eq!(result["decision"], "approved", "{result}");
    assert_eq!(result["approval_ref"], signed_ref(), "{result}");
    assert_eq!(result["approval_ref"]["standing_id"], Value::Null);
    assert_eq!(result["job_id"], JOB_ID);
    assert_eq!(result["decision_hash"], summary_hash());
    assert_eq!(result["decided_by"], OWNER);
    assert_eq!(result["human_task_id"], "dwc_0123456789abcdef");
    assert_eq!(state.seq_calls.load(Ordering::SeqCst), 1);
    assert_eq!(result["seq"], state.seq_out.load(Ordering::SeqCst));

    let forwarded = state.approval_requests.lock().await.clone();
    assert_eq!(forwarded.len(), 1);
    let body = &forwarded[0];
    for member in ["v", "t", "seq", "paths", "app_id", "expires_at"] {
        assert!(
            body.get(member).is_none(),
            "`{member}` must not be sent: {body}"
        );
    }
    assert_eq!(body["job_id"], JOB_ID);
    assert_eq!(body["kind"], "replay_web");
    assert_eq!(body["level"], 3);
    assert_eq!(body["effect"], "write");
    assert_eq!(body["origin"], "https://example.gov.vn");
    assert_eq!(body["decision_hash"], summary_hash());
    assert_eq!(state.unauthorised.load(Ordering::SeqCst), 0);
}

/// A person must decide: nothing is sent now, and the decision arrives on a
/// later outbox tick under the `seq` the CORE assigned to it.
///
/// Red if `pending` is answered (with anything) instead of left for the
/// tick, or if the outbox tick stops asking `…/approval-results` (the result
/// never arrives), or if the gateway numbers the result itself.
#[tokio::test]
async fn a_pending_approval_is_silent_now_and_delivered_on_a_later_tick_with_the_core_seq() {
    let (core, state) = stub_core().await;
    *state.approval_reply.lock().await = Some(json!({
        "decision": "pending", "approval_ref": null, "reason": null, "decided_by": null,
        "decided_at": null, "confirmation_id": "dwc_0123456789abcdef", "decision_hash": null
    }));
    let gateway = start_gateway(core).await;
    let (mut socket, hello) = attach_with(gateway, json!({})).await;

    send_json(&mut socket, approval_request(3)).await;
    eventually("the request never reached the core", || async {
        state.approval_requests.lock().await.len() == 1
    })
    .await;
    // Several outbox ticks (60 ms each) pass with nothing decided.
    let early = approval_results_within(&mut socket, Duration::from_millis(500)).await;
    assert!(
        early.is_empty(),
        "a pending request was answered: {early:?}"
    );
    assert_eq!(state.seq_calls.load(Ordering::SeqCst), 0);

    // A person presses Xác nhận on the Portal.
    state
        .approval_results
        .lock()
        .await
        .push_back(decided("approved", signed_ref()));
    let result = next_frame(&mut socket, "approval_result").await;

    assert_eq!(result["decision"], "approved", "{result}");
    assert_eq!(result["approval_ref"], signed_ref());
    assert_eq!(result["human_task_id"], "dwc_0123456789abcdef");
    assert_eq!(result["seq"], state.seq_out.load(Ordering::SeqCst));
    assert_eq!(
        state.seq_calls.load(Ordering::SeqCst),
        0,
        "the core numbered this result; the gateway must not ask for another seq"
    );
    let reads = state.approval_result_reads.lock().await.clone();
    assert!(reads.len() >= 3, "{reads:?}");
    assert_eq!(reads[0]["lease_id"], hello["lease_id"]);
    assert_eq!(reads[0]["lease_pod"], "edge-test-0");
    assert_eq!(state.unauthorised.load(Ordering::SeqCst), 0);
}

/// The core cannot be asked: the machine gets a named rejection at once —
/// never silence, never an approval.
///
/// Red if a core error stops producing the fail-closed answer (no frame
/// arrives) or produces anything but `rejected` + `core_unavailable`.
#[tokio::test]
async fn a_core_that_cannot_be_asked_gets_a_fail_closed_rejection() {
    let (core, state) = stub_core().await;
    // `approval_reply` left `None`: `…/approvals` answers HTTP 500.
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;

    send_json(&mut socket, approval_request(3)).await;
    let result = next_frame(&mut socket, "approval_result").await;

    assert_fail_closed(&result);
    assert_eq!(state.approval_requests.lock().await.len(), 1);
    assert_eq!(result["seq"], state.seq_out.load(Ordering::SeqCst));
}

/// A reply this build cannot read is not a decision: each one below is
/// answered fail-closed, and the channel survives all of them.
///
/// Red if an unreadable reply is passed through (an unknown verdict read as
/// approval, or a malformed reference forwarded), or ends the channel.
#[tokio::test]
async fn a_reply_the_gateway_cannot_read_is_a_fail_closed_rejection() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;

    let garbage = [
        json!({"decision": "maybe"}),
        json!({"verdict": "approved"}),
        json!({"decision": "approved", "approval_ref": {"v": 1, "approval_id": "nope"}}),
        json!({"decision": "approved", "decision_hash": "not-a-hash"}),
        json!(["approved"]),
    ];
    for (index, reply) in garbage.iter().enumerate() {
        *state.approval_reply.lock().await = Some(reply.clone());
        send_json(&mut socket, approval_request(3 + index as u64)).await;
        let result = next_frame(&mut socket, "approval_result").await;
        assert_fail_closed(&result);
    }
    assert_eq!(state.approval_requests.lock().await.len(), garbage.len());
}

/// Same rule as the job lease: a failed `…/approval-results` read is "nothing
/// this tick", and the decided result still lands on a later one.
///
/// Red if the read error propagates (the socket closes before the result).
#[tokio::test]
async fn a_failed_result_read_keeps_the_channel_and_the_result_still_arrives() {
    let (core, state) = stub_core().await;
    *state.approval_result_failures.lock().await = 3;
    state
        .approval_results
        .lock()
        .await
        .push_back(decided("expired", Value::Null));
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;

    let result = next_frame(&mut socket, "approval_result").await;

    assert_eq!(result["decision"], "expired", "{result}");
    assert!(result.get("approval_ref").is_none(), "{result}");
    assert_eq!(*state.approval_result_failures.lock().await, 0);
}

fn assert_fail_closed(result: &Value) {
    assert_eq!(result["decision"], "rejected", "{result}");
    assert_eq!(result["reason"], "core_unavailable", "{result}");
    assert_eq!(result["job_id"], JOB_ID);
    // Echoed from the REQUEST: the host refuses a result whose hash differs.
    assert_eq!(result["decision_hash"], summary_hash());
    assert!(result.get("approval_ref").is_none(), "{result}");
}
