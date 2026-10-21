//! R-13 on the wire: a paused job's question leaves through the loop (the job
//! task cannot touch the socket), and the gateway's answer reaches that job
//! with its `approval_ref` exactly as received. Split out for size (§6.2).

use super::*;
use crate::write_gate::PendingAsk;

#[tokio::test]
async fn a_question_goes_out_on_the_loop_and_the_answer_reaches_its_job() {
    // RED when the loop stops draining the gate (the person is never asked and
    // every confirmed submit times out) or stops handing `approval_result` to
    // the waiting job (the "Xác nhận" never reaches the machine).
    let host = linked_host();
    let mut channel = Channel::new(journal("r13"), Duration::from_secs(60));
    let (mut socket, inbound, out) = wire();
    let waiting = host.device.approvals().ask(PendingAsk {
        job_id: "ej_0d13aaaa0d13".into(),
        kind: crate::contracts::EdgeJobKind::ReplayWeb,
        level: 3,
        summary: "Gửi biểu mẫu \"Gửi tờ khai\" trên https://portal.test".into(),
        origin: Some("https://portal.test".into()),
        decision_hash: "c".repeat(64),
        expires_at: "2026-12-31T00:00:00Z".parse().unwrap(),
        notice: "Cần bạn xác nhận gửi biểu mẫu trên https://portal.test".into(),
    });
    let reference = crate::write_confirm::tests::signed_reference();
    let driver = {
        let reference = reference.clone();
        async move {
            let mut d = Driver::new(out);
            let asked = d
                .until("the approval_request", |f| f["t"] == "approval_request")
                .await;
            assert_eq!(asked["job_id"], "ej_0d13aaaa0d13");
            assert_eq!(asked["decision_hash"], "c".repeat(64));
            assert!(asked["seq"].as_u64().unwrap() >= 1, "an outbound sequence");
            inbound
                .send(text(serde_json::json!({
                    "v": 1, "t": "approval_result", "seq": 1, "job_id": "ej_0d13aaaa0d13",
                    "decision": "approved", "decision_hash": "c".repeat(64),
                    "approval_ref": reference,
                })))
                .unwrap();
            d.until("the ack", |f| f["t"] == "ack" && f["seq"] == 1)
                .await;
            drop(inbound);
        }
    };
    let (served, ()) = tokio::join!(channel.serve(&host, &mut socket), driver);
    assert_eq!(served.expect("a clean close"), Stop::Closed);
    let answer = tokio::time::timeout(Duration::from_secs(1), waiting)
        .await
        .expect("the answer reached the job")
        .expect("the waiter was kept");
    assert_eq!(
        answer.decision,
        crate::contracts::schemas::EdgeFrameApprovalResultDecision::Approved
    );
    assert_eq!(
        answer.approval_ref,
        Some(reference),
        "verified later on the bytes that arrived"
    );
}
