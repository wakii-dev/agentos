//! `test_replay.rs` — pure parts. The run itself is driven end to end in
//! `job_kinds_tests.rs` (through `runtime::execute`).

use super::*;

fn job(payload: serde_json::Value) -> EdgeJob {
    serde_json::from_value(serde_json::json!({
        "job_id": "ej_9f1c2d3e4a5b", "run_id": "etr_0123456789abcdef", "step_id": "fetch_0",
        "kind": "replay_test", "payload": payload, "status": "queued",
        "test_replay_id": "etr_0123456789abcdef",
        "timeout_at": "2026-12-31T00:00:00Z",
    }))
    .expect("contract job")
}

fn body(value: serde_json::Value) -> serde_json::Map<String, serde_json::Value> {
    value.as_object().unwrap().clone()
}

#[test]
fn the_stop_point_must_be_stated_explicitly() {
    // RED when an absent key is read as "no commit point": a write recording's
    // test would then run its submit.
    assert_eq!(
        stop_before_seq(&job(serde_json::json!({}))),
        Err("payload:stop_before_seq_missing")
    );
    assert_eq!(
        stop_before_seq(&job(serde_json::json!({ "stop_before_seq": null }))),
        Ok(None)
    );
    assert_eq!(
        stop_before_seq(&job(serde_json::json!({ "stop_before_seq": 9 }))),
        Ok(Some(9))
    );
    assert_eq!(
        stop_before_seq(&job(serde_json::json!({ "stop_before_seq": "9" }))),
        Err("payload:stop_before_seq")
    );
}

#[test]
fn a_success_counts_only_when_it_stopped_where_it_was_told() {
    let stopped = body(serde_json::json!({ "status": "success", "stopped_before_seq": 9 }));
    assert!(reached_stop(&stopped, Some(9)));
    assert!(!reached_stop(&stopped, Some(8)));
    assert!(
        !reached_stop(&stopped, None),
        "stopped although nothing was to stop"
    );
    let to_the_end = body(serde_json::json!({ "status": "success" }));
    assert!(reached_stop(&to_the_end, None));
    assert!(
        !reached_stop(&to_the_end, Some(9)),
        "ran past (or never met) the submit"
    );
}

#[test]
fn a_mismatch_names_the_step_and_key_never_a_value() {
    let named =
        body(serde_json::json!({ "status": "account_mismatch", "step_seq": 3, "key": "mst" }));
    assert_eq!(mismatch_detail(&named), "account_mismatch:3:mst");
    let odd =
        body(serde_json::json!({ "status": "account_mismatch", "step_seq": 3, "key": "Đà Nẵng" }));
    assert_eq!(mismatch_detail(&odd), "account_mismatch");
}

#[test]
fn only_a_bounded_jpeg_is_uploaded() {
    let jpeg = base64::engine::general_purpose::STANDARD.encode([0xFF, 0xD8, 0xFF, 0xE0, 1, 2]);
    let shot = serde_json::json!({ "format": "jpeg", "data": jpeg });
    assert_eq!(decode_screenshot(&shot).map(|b| b.len()), Some(6));
    let png = base64::engine::general_purpose::STANDARD.encode([0x89, b'P', b'N', b'G']);
    assert!(decode_screenshot(&serde_json::json!({ "format": "jpeg", "data": png })).is_none());
    assert!(decode_screenshot(&serde_json::json!({ "format": "png", "data": jpeg })).is_none());
    let mut huge = vec![0xFF, 0xD8];
    huge.resize(MAX_SCREENSHOT_BYTES + 1, 0);
    let huge = base64::engine::general_purpose::STANDARD.encode(huge);
    assert!(decode_screenshot(&serde_json::json!({ "format": "jpeg", "data": huge })).is_none());
}

fn with_steps() -> EdgeJob {
    job(serde_json::json!({
        "steps": [
            { "seq": 0, "action": "navigate", "url": "https://portal.test/login" },
            { "seq": 1, "action": "__login_phase_end" },
            { "seq": 2, "action": "read_text" },
            { "seq": 3, "action": "input" },
            { "seq": 4, "action": "click" },
            { "seq": 5, "action": "download" },
        ],
        "stop_before_seq": null,
    }))
}

fn statuses(report: &serde_json::Value) -> Vec<&str> {
    report["steps"]
        .as_array()
        .unwrap()
        .iter()
        .map(|s| s["status"].as_str().unwrap())
        .collect()
}

#[test]
fn the_report_marks_each_step_where_the_run_ended() {
    // S1-D §1a: the server derives the per-step result ("FAIL tại đúng bước số
    // N") and the picture link from this file — RED when the row of the failed
    // step loses its status or its screenshot key.
    let failed = body(serde_json::json!({
        "status": "failed", "reason": "step_4_element_not_found", "failed_step_seq": 4,
    }));
    let report = replay_report(&with_steps(), &failed, Some("edge/t/etr/s/failed-step.jpg"));
    assert_eq!(
        statuses(&report),
        ["skipped", "skipped", "ok", "ok", "failed", "skipped"]
    );
    assert_eq!(report["steps"][4]["error"], "step_4_element_not_found");
    assert_eq!(
        report["steps"][4]["screenshot_object_key"],
        "edge/t/etr/s/failed-step.jpg"
    );
    assert_eq!(
        report["steps"][3]["screenshot_object_key"],
        serde_json::Value::Null
    );
    assert_eq!(report["failed_step_seq"], 4);
    assert_eq!(report["fail_reason"], "step_failed");

    let stopped = body(serde_json::json!({ "status": "success", "stopped_before_seq": 4 }));
    let report = replay_report(&with_steps(), &stopped, None);
    assert_eq!(
        statuses(&report),
        ["skipped", "skipped", "ok", "ok", "skipped", "skipped"]
    );
    assert_eq!(report["stopped_before_seq"], 4);
    assert_eq!(report["fail_reason"], serde_json::Value::Null);

    let whole = body(serde_json::json!({ "status": "success" }));
    let report = replay_report(&with_steps(), &whole, None);
    assert_eq!(
        statuses(&report),
        ["skipped", "skipped", "ok", "ok", "ok", "ok"]
    );

    let mismatch =
        body(serde_json::json!({ "status": "account_mismatch", "step_seq": 2, "key": "mst" }));
    let report = replay_report(&with_steps(), &mismatch, None);
    assert_eq!(
        statuses(&report),
        [
            "skipped", "skipped", "failed", "skipped", "skipped", "skipped"
        ]
    );
    assert_eq!(report["account_mismatch"], serde_json::json!(["mst"]));
    assert_eq!(report["fail_reason"], "account_mismatch");

    let login = body(serde_json::json!({ "status": "login_required", "at_seq": 3 }));
    let report = replay_report(&with_steps(), &login, None);
    assert_eq!(
        statuses(&report),
        ["skipped", "skipped", "ok", "skipped", "skipped", "skipped"]
    );
    assert_eq!(report["fail_reason"], "login_required");

    let refused = refused_report(&with_steps(), Some("profile_unavailable"));
    assert!(statuses(&refused).iter().all(|s| *s == "skipped"));
    assert_eq!(refused["fail_reason"], "profile_unavailable");
}

#[test]
fn the_extension_reason_and_seq_reach_the_report_as_a_bounded_code() {
    // TD-1157: RED when the report drops the extension's reason (the server then
    // only ever sees `step_failed`) or passes its raw text on.
    let failed = body(serde_json::json!({
        "status": "failed", "reason": "step_2_element_not_found", "failed_step_seq": 2,
    }));
    let report = replay_report(&with_steps(), &failed, None);
    assert_eq!(report["reason_code"], "step_2_element_not_found");
    assert_eq!(report["failed_step_seq"], 2);
    assert_eq!(report["steps"][2]["error"], "step_2_element_not_found");
    assert_eq!(
        step_failure(&failed),
        "step_failed:2:step_2_element_not_found"
    );

    // R-20: the capture refusals are kept as they are, never `reason_unparseable`.
    for code in ["step_2_page_unreachable", "step_2_capture_too_large"] {
        let refused = body(serde_json::json!({
            "status": "failed", "reason": code, "failed_step_seq": 2,
        }));
        assert_eq!(reason_code(&refused), code);
    }

    // No step named (refused before the first step): the code still travels.
    let busy = body(serde_json::json!({ "status": "failed", "reason": "busy" }));
    let report = replay_report(&with_steps(), &busy, None);
    assert_eq!(report["reason_code"], "busy");
    assert_eq!(report["failed_step_seq"], serde_json::Value::Null);
    assert_eq!(step_failure(&busy), "step_failed:busy");

    // A CdpError's free-text detail never leaves: only its code is kept.
    let cdp = body(serde_json::json!({
        "status": "failed", "failed_step_seq": 3,
        "reason": "page_exception: Uncaught TypeError at https://portal.test/?token=abc",
    }));
    assert_eq!(
        replay_report(&with_steps(), &cdp, None)["reason_code"],
        "page_exception"
    );

    let success = body(serde_json::json!({ "status": "success" }));
    assert_eq!(
        replay_report(&with_steps(), &success, None)["reason_code"],
        serde_json::Value::Null
    );
    assert_eq!(
        refused_report(&with_steps(), None)["reason_code"],
        serde_json::Value::Null
    );
}

#[test]
fn an_unparseable_reason_becomes_one_fixed_code_never_the_text() {
    // RED when a malformed reason is passed on (free text, a value, a URL) or
    // silently becomes a plausible code.
    let long = format!("step_{}", "x".repeat(MAX_REASON_LEN));
    for raw in [
        serde_json::json!("Không thấy nút Tải về"),
        serde_json::json!("https://portal.test/export?id=7"),
        serde_json::json!("TypeError"),
        serde_json::json!("nguyen.van.a@fpt.com"),
        serde_json::json!("made_up_family"),
        serde_json::json!(long),
        serde_json::json!(""),
        serde_json::json!(42),
        serde_json::Value::Null,
    ] {
        let failed =
            body(serde_json::json!({ "status": "failed", "reason": raw, "failed_step_seq": 1 }));
        assert_eq!(reason_code(&failed), REASON_UNPARSEABLE, "{raw}");
        let report = replay_report(&with_steps(), &failed, None);
        assert_eq!(report["reason_code"], REASON_UNPARSEABLE, "{raw}");
    }
    let missing = body(serde_json::json!({ "status": "failed" }));
    assert_eq!(step_failure(&missing), "step_failed:reason_unparseable");
    let fits = format!("step_{}", "x".repeat(MAX_REASON_LEN - 5));
    let at_bound = body(serde_json::json!({ "status": "failed", "reason": fits }));
    assert_eq!(reason_code(&at_bound).len(), MAX_REASON_LEN);
}
