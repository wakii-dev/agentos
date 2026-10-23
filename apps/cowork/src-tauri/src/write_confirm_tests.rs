//! Unit tests for `write_confirm` (R-13): the level lift, the reference, the
//! filled-value check. Shared fixtures are `pub` for `write_confirm_run_tests`.

use super::*;
use crate::contracts::EdgeJobKind;
use crate::enforcer::{self, Decision};
use crate::policy::fixtures::{far_future, now, pack_body, sign, signing_key};

pub const DEVICE_ID: &str = "dev_0123456789ab";
pub const JOB_ID: &str = "ej_9f1c2d3e4a5b";

/// The summary of a two-field form: a name and a sensitive PIN.
pub fn summary() -> serde_json::Value {
    serde_json::json!({
        "workflow_id": "wf_1",
        "workflow_name": "Nộp tờ khai",
        "step_name": "Gửi tờ khai",
        "origin": "https://portal.test",
        "page_url": null,
        "fields": [
            { "seq": 1, "label": "Mã số thuế", "value": "0101234567", "sensitive": false },
            { "seq": 2, "label": "Mã PIN", "value": null, "sensitive": true },
        ],
    })
}

pub fn confirm_block(summary: &serde_json::Value) -> serde_json::Value {
    serde_json::json!({
        "before_seq": 3,
        "summary": summary,
        "summary_hash": sha256_canonical(summary),
        "timeout_s": 600,
    })
}

/// A recorded form submit at L3: fill (1, 2), submit (3), read back (4).
pub fn confirm_job(level: u8, confirm: Option<serde_json::Value>) -> EdgeJob {
    let mut payload = serde_json::json!({
        "level": level,
        "origin": "https://portal.test",
        "steps": [
            { "seq": 0, "action": "navigate", "url": "https://portal.test/form" },
            { "seq": 1, "action": "input", "value": "0101234567",
              "selectors": [{ "strategy": "css", "value": "#mst" }] },
            { "seq": 2, "action": "input", "value": "", "sensitive": true,
              "selectors": [{ "strategy": "css", "value": "#pin" }] },
            { "seq": 3, "action": "click", "selectors": [{ "strategy": "css", "value": "#gui" }] },
        ],
    });
    if let Some(confirm) = confirm {
        payload["confirm"] = confirm;
    }
    serde_json::from_value(serde_json::json!({
        "job_id": JOB_ID, "run_id": "run_1", "step_id": "gui-to-khai",
        "kind": "replay_web", "payload": payload, "profile": { "mode": "default" },
        "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
    }))
    .unwrap()
}

/// A reference the server would issue for [`confirm_job`] on [`DEVICE_ID`].
pub fn reference_body() -> serde_json::Value {
    serde_json::json!({
        "v": 1, "approval_id": "dwc_00000001", "tenant_id": "fptshop",
        "job_id": JOB_ID, "run_id": "run_1", "step_id": "gui-to-khai",
        "device_id": DEVICE_ID, "level": 3,
        "summary_hash": sha256_canonical(&summary()),
        "mode": "manual", "standing_id": null,
        "issued_at": "2026-10-17T05:59:00Z", "expires_at": far_future(),
    })
}

pub fn signed_reference() -> serde_json::Value {
    sign(&reference_body())
}

fn confirm() -> WriteConfirm {
    read_confirm(&confirm_job(3, Some(confirm_block(&summary()))).payload).expect("valid")
}

fn binding() -> RefBinding {
    RefBinding::for_job(
        &confirm_job(3, Some(confirm_block(&summary()))),
        DEVICE_ID,
        3,
        &confirm(),
    )
}

fn verify(reference: &serde_json::Value) -> Result<(), &'static str> {
    verify_ref(
        Some(reference),
        &signing_key().verifying_key(),
        &binding(),
        now(),
    )
}

fn pack() -> crate::contracts::PolicyPack {
    let mut body = pack_body(1, far_future());
    body["allowlist"] = serde_json::json!({ "origins": ["https://portal.test"], "apps": [] });
    crate::policy::verify_pack(&sign(&body), &signing_key().verifying_key(), now()).unwrap()
}

fn decide(job: &EdgeJob) -> Decision {
    enforcer::decide(Some(&pack()), &crate::jobs::job_request(job))
}

#[test]
fn only_a_hash_checked_confirm_lifts_one_level_and_only_into_confirm() {
    // The pack is L2 (the fixture's max_level). RED when the lift goes (the
    // L3 submit is `level_exceeded` on every real machine, OQ-R8-1) or when it
    // stops requiring every one of its conditions.
    let good = Some(confirm_block(&summary()));
    assert_eq!(decide(&confirm_job(3, good.clone())), Decision::Confirm);
    assert!(!Decision::Confirm.is_allowed(), "never a plain allow");

    let denied = Decision::Deny {
        reason: enforcer::LEVEL_EXCEEDED,
    };
    assert_eq!(decide(&confirm_job(3, None)), denied, "no confirm block");
    // Review Pass 2: a block that is present but does not read (hash mismatch,
    // field twice, other origin) or rides another kind is denied by name — at L3
    // AND under the ceiling, where it used to fall through to a plain replay.
    let unreadable = Decision::Deny {
        reason: crate::write_confirm::WRITE_CONFIRM_MISMATCH,
    };
    let mut forged = confirm_block(&summary());
    forged["summary"]["fields"][0]["value"] = serde_json::json!("9999999999");
    for level in [2, 3] {
        assert_eq!(
            decide(&confirm_job(level, Some(forged.clone()))),
            unreadable,
            "hash mismatch at L{level}"
        );
    }
    assert_eq!(decide(&confirm_job(4, good.clone())), denied, "L4 never");
    let mut record = confirm_job(3, good.clone());
    record.kind = EdgeJobKind::RecordWeb;
    assert_eq!(decide(&record), unreadable, "only a replay");
    // At or under the ceiling a form submit STILL pauses for a reference (B
    // 2026-10-21: the machine never decides a write alone); without a confirm
    // block it is a plain allow, as before R-13.
    assert_eq!(decide(&confirm_job(2, good.clone())), Decision::Confirm);
    assert_eq!(decide(&confirm_job(2, None)), Decision::Allow);
    // A job confirmed for one site cannot act on another: the summary's origin
    // must be the job's (the allowlist checks the job's).
    let mut elsewhere = confirm_job(3, good);
    elsewhere.payload["origin"] = serde_json::json!("https://evil.example");
    assert_eq!(decide(&elsewhere), unreadable);
    assert_eq!(
        crate::write_confirm::read_confirm(&elsewhere.payload).unwrap_err(),
        "confirm_origin_mismatch"
    );
    // The lift loosens no other rule.
    let mut plain = confirm_job(2, None);
    plain.payload["origin"] = serde_json::json!("https://evil.example");
    assert_eq!(
        decide(&plain),
        Decision::Deny {
            reason: enforcer::ALLOWLIST_MISS
        }
    );
}

#[test]
fn a_malformed_confirm_block_is_refused_by_name() {
    let payload = |confirm: serde_json::Value| confirm_job(3, Some(confirm)).payload;
    let mut timeout = confirm_block(&summary());
    timeout["timeout_s"] = serde_json::json!(5);
    assert_eq!(
        read_confirm(&payload(timeout)),
        Err("confirm_timeout_range")
    );
    let mut late = summary();
    late["fields"][0]["seq"] = serde_json::json!(3);
    assert_eq!(
        read_confirm(&payload(confirm_block(&late))),
        Err("confirm_field_after_commit")
    );
    let mut twice = summary();
    twice["fields"][1]["seq"] = serde_json::json!(1);
    assert_eq!(
        read_confirm(&payload(confirm_block(&twice))),
        Err("confirm_field_twice")
    );
    let mut extra = confirm_block(&summary());
    extra["auto_submit"] = serde_json::json!(true);
    assert_eq!(read_confirm(&payload(extra)), Err("confirm_shape"));
    assert_eq!(
        read_confirm(&confirm_job(3, None).payload),
        Err("confirm_missing")
    );
}

#[test]
fn a_reference_verifies_only_when_every_binding_and_the_signature_hold() {
    assert_eq!(verify(&signed_reference()), Ok(()));
    // Tampered after signing.
    let mut tampered = signed_reference();
    tampered["level"] = serde_json::json!(2);
    assert_eq!(verify(&tampered), Err("ref_signature"));
    // Signed by someone else.
    let foreign = {
        use ed25519_dalek::Signer as _;
        let mut r = signed_reference();
        let key = ed25519_dalek::SigningKey::from_bytes(&[9u8; 32]);
        let sig = key.sign(&crate::policy::signing_payload(&reference_body()).unwrap());
        r["signature"]["sig"] = serde_json::json!(B64.encode(sig.to_bytes()));
        r
    };
    assert_eq!(verify(&foreign), Err("ref_signature"));
    // Correctly signed, bound to something else.
    for (member, value, reason) in [
        ("job_id", "ej_00000000aaaa", "ref_other_job"),
        ("run_id", "run_2", "ref_other_job"),
        ("step_id", "other-step", "ref_other_job"),
        ("device_id", "dev_ffffffffffff", "ref_other_device"),
        (
            "summary_hash",
            "0000000000000000000000000000000000000000000000000000000000000000",
            "ref_summary_hash",
        ),
        ("expires_at", "2026-10-17T05:59:30Z", "ref_expired"),
    ] {
        let mut body = reference_body();
        body[member] = serde_json::json!(value);
        assert_eq!(verify(&sign(&body)), Err(reason), "{member}");
    }
    let mut level = reference_body();
    level["level"] = serde_json::json!(2);
    assert_eq!(verify(&sign(&level)), Err("ref_level"));
    // Shape: a v2 or an unknown member is not a reference this host reads.
    let mut v2 = reference_body();
    v2["v"] = serde_json::json!(2);
    assert_eq!(verify(&sign(&v2)), Err("ref_shape"));
    let mut extra = reference_body();
    extra["scope"] = serde_json::json!("all");
    assert_eq!(verify(&sign(&extra)), Err("ref_shape"));
    assert_eq!(
        verify_ref(None, &signing_key().verifying_key(), &binding(), now()),
        Err("ref_missing")
    );
}

#[test]
fn what_was_filled_must_be_exactly_what_the_person_is_shown() {
    let body = |filled: serde_json::Value| {
        serde_json::json!({ "status": "paused", "filled": filled })
            .as_object()
            .unwrap()
            .clone()
    };
    let ok = serde_json::json!([
        { "seq": 1, "value": "0101234567" }, { "seq": 2, "value": null },
    ]);
    assert_eq!(check_filled(&confirm(), &body(ok)), Ok(()));
    for (filled, reason) in [
        (
            serde_json::json!([{ "seq": 1, "value": "0399999999" }]),
            "filled_differs",
        ),
        (
            serde_json::json!([{ "seq": 2, "value": null }]),
            "filled_differs",
        ),
        (
            serde_json::json!([
                { "seq": 1, "value": "0101234567" }, { "seq": 2, "value": null },
                { "seq": 0, "value": "x" },
            ]),
            "filled_unannounced",
        ),
        (
            serde_json::json!([{ "seq": 1, "value": "0101234567" }, { "seq": 1, "value": "0101234567" }]),
            "filled_twice",
        ),
        (
            serde_json::json!([{ "seq": 1, "value": 3 }]),
            "filled_value",
        ),
        // Review R-13 #5: the sensitive field must have been filled (as `null`).
        (
            serde_json::json!([{ "seq": 1, "value": "0101234567" }]),
            "filled_differs",
        ),
        (
            serde_json::json!([{ "seq": 1, "value": "0101234567" }, { "seq": 2, "value": "pw" }]),
            "filled_differs",
        ),
    ] {
        assert_eq!(check_filled(&confirm(), &body(filled)), Err(reason));
    }
    assert_eq!(
        check_filled(&confirm(), serde_json::json!({}).as_object().unwrap()),
        Err("filled_missing")
    );
}

#[test]
fn the_question_hides_a_sensitive_field_and_fits_the_frame() {
    let text = summary_text(&confirm());
    assert!(text.contains("https://portal.test"), "{text}");
    assert!(text.contains("Mã số thuế = 0101234567"), "{text}");
    assert!(text.contains("Mã PIN = (ẩn)"), "{text}");
    // A server that wrongly sent a sensitive value still does not get it shown.
    let mut leaky = summary();
    leaky["fields"][1]["value"] = serde_json::json!("PIN-777");
    let leaked = read_confirm(&confirm_job(3, Some(confirm_block(&leaky))).payload).unwrap();
    assert!(!summary_text(&leaked).contains("PIN-777"));

    let mut long = summary();
    long["fields"][0]["value"] = serde_json::json!("9".repeat(2000));
    let long = read_confirm(&confirm_job(3, Some(confirm_block(&long))).payload).unwrap();
    assert_eq!(summary_text(&long).chars().count(), SUMMARY_MAX_CHARS);
}

#[test]
fn the_wait_is_the_shortest_of_the_three_bounds() {
    let job = confirm_job(3, Some(confirm_block(&summary())));
    let at = now();
    assert_eq!(
        deadline(&confirm(), &job, at),
        at + chrono::Duration::seconds(600)
    );
    let mut long = confirm();
    long.timeout_s = 3600;
    assert_eq!(
        deadline(&long, &job, at),
        at + chrono::Duration::minutes(15)
    );
    let mut late = job.clone();
    late.timeout_at = at + chrono::Duration::seconds(40);
    assert_eq!(deadline(&confirm(), &late, at), late.timeout_at);
}

#[test]
fn the_host_waits_no_longer_than_the_extension_keeps_the_tab() {
    // `PAUSED_SESSION_MAX_MS` in the extension is the other half of
    // `MAX_CONFIRM_WAIT`: if the browser lets go first, an approval would
    // resume a session that no longer exists.
    let path = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../cowork-extension/src/replay-job.ts");
    let text = std::fs::read_to_string(&path).expect("extension source");
    assert!(
        text.contains("PAUSED_SESSION_MAX_MS = 15 * 60 * 1000"),
        "the extension's pause bound moved; keep it equal to MAX_CONFIRM_WAIT"
    );
    assert_eq!(MAX_CONFIRM_WAIT, Duration::from_secs(15 * 60));
}

/// The language boundary (rules §8.5): a reference the SERVER signed in Python
/// (`services/tests/test_write_approval_ref_crosslang.py` regenerates and pins
/// this file) verifies here, and its summary hashes to the same digest. Red on
/// either side means the canonical form or the signing input drifted.
#[test]
fn the_server_signed_fixture_verifies() {
    let fixture: serde_json::Value = serde_json::from_str(include_str!(
        "../../../../services/tests/fixtures/write_approval_ref.json"
    ))
    .expect("fixture json");
    assert_eq!(
        sha256_canonical(&fixture["summary"]),
        fixture["summary_hash"].as_str().unwrap(),
        "the host hashes the server's summary to the same digest"
    );
    let key_bytes: [u8; 32] = B64
        .decode(fixture["public_key_b64"].as_str().unwrap())
        .unwrap()
        .try_into()
        .unwrap();
    let key = VerifyingKey::from_bytes(&key_bytes).unwrap();
    let reference = &fixture["ref"];
    let binding = RefBinding {
        job_id: reference["job_id"].as_str().unwrap().into(),
        run_id: reference["run_id"].as_str().unwrap().into(),
        step_id: reference["step_id"].as_str().unwrap().into(),
        device_id: reference["device_id"].as_str().unwrap().into(),
        level: 3,
        summary_hash: fixture["summary_hash"].as_str().unwrap().into(),
    };
    let issued = DateTime::parse_from_rfc3339("2026-10-21T03:00:00Z")
        .unwrap()
        .with_timezone(&Utc);
    assert_eq!(verify_ref(Some(reference), &key, &binding, issued), Ok(()));
    // Re-encoding through the typed struct would drop `"standing_id": null`;
    // verifying anything but the bytes received must fail.
    let mut stripped = reference.clone();
    stripped.as_object_mut().unwrap().remove("standing_id");
    assert_eq!(
        verify_ref(Some(&stripped), &key, &binding, issued),
        Err("ref_signature")
    );
}

#[test]
fn a_reference_is_single_use_and_never_issued_in_the_future() {
    // Review Pass 2. RED when `consume_ref` forgets, or when the issued_at check goes.
    let gate = crate::write_gate::ApprovalGate::default();
    let until = now() + chrono::Duration::seconds(600);
    assert!(gate.consume_ref("dwc_aa", until, now()));
    assert!(
        !gate.consume_ref("dwc_aa", until, now()),
        "the same reference twice"
    );
    assert!(
        gate.consume_ref("dwc_aa", until, until + chrono::Duration::seconds(1)),
        "forgotten only once it would have expired anyway"
    );

    let mut body = reference_body();
    body["issued_at"] = serde_json::json!("2099-01-01T00:00:00Z");
    body["expires_at"] = serde_json::json!("2099-01-01T00:10:00Z");
    let signed = sign(&body);
    let job = confirm_job(3, Some(confirm_block(&summary())));
    let confirm = crate::write_confirm::read_confirm(&job.payload).unwrap();
    let binding = crate::write_confirm::RefBinding::for_job(&job, DEVICE_ID, 3, &confirm);
    assert_eq!(
        crate::write_confirm::verify_ref(
            Some(&signed),
            &signing_key().verifying_key(),
            &binding,
            now()
        ),
        Err("ref_issued_future")
    );
}
