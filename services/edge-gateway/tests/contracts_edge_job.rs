//! The job shape, as this service will read it off the device channel.
//!
//! These tests are the Rust half of a boundary that has three other halves:
//! the Cowork host (Rust), the Temporal worker (Python) and the portal
//! (TypeScript) all generate types from `contracts/schemas/edge-job.schema.json`.
//! What is asserted here is therefore not "serde works" but that the
//! constraints written into the contract are still enforced after generation —
//! the enum without `op`, the id patterns, the closed object. If a regeneration
//! loosened one of them, this file is where it shows up instead of in a
//! production frame.

use edge_gateway::contracts::{EdgeJob, EdgeJobKind, EdgeJobStatus};

/// A job as the gateway dispatches it: no device picked yet, nothing finished.
/// Optional fields are *absent* rather than null, which is how the server emits
/// them (`skip_serializing_if = Option::is_none`).
const DISPATCHED: &str = r#"{
  "created_at": "2026-10-15T03:21:00Z",
  "job_id": "ej_9f1c2d3e4a5b",
  "kind": "replay_web",
  "payload": { "recording_id": "rec_42", "headless": false },
  "run_id": "run_2026w42_0137",
  "status": "queued",
  "step_id": "download-invoice-pdf",
  "timeout_at": "2026-10-15T03:36:00Z",
  "user_scope": "f1d2c3b4-a596-4c7d-8e9f-0a1b2c3d4e5f"
}"#;

/// The same job on its way back, finished, with every optional field populated.
const SUCCEEDED: &str = r#"{
  "created_at": "2026-10-15T03:21:00Z",
  "decision_hash": "3b1f8d2c4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e",
  "device_id": "dev_7c4ab9e1",
  "finished_at": "2026-10-15T03:24:11Z",
  "job_id": "ej_9f1c2d3e4a5b",
  "kind": "file_read",
  "payload": { "path": "exports/october.csv" },
  "policy_version": 3,
  "result_ref": {
    "bytes": 20480,
    "object_key": "runs/run_2026w42_0137/steps/download-invoice-pdf/october.csv",
    "sha256": "9a0b1c2d3e4f50617283940a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e"
  },
  "run_id": "run_2026w42_0137",
  "seq_last": 12,
  "started_at": "2026-10-15T03:21:04Z",
  "status": "succeeded",
  "step_id": "download-invoice-pdf",
  "timeout_at": "2026-10-15T03:36:00Z"
}"#;

#[test]
fn a_dispatched_job_deserialises_field_for_field() {
    let job: EdgeJob = serde_json::from_str(DISPATCHED).expect("the sample must parse");

    assert_eq!(job.job_id.as_str(), "ej_9f1c2d3e4a5b");
    assert_eq!(job.run_id.as_str(), "run_2026w42_0137");
    assert_eq!(job.step_id.as_str(), "download-invoice-pdf");
    assert_eq!(job.kind, EdgeJobKind::ReplayWeb);
    assert_eq!(job.status, EdgeJobStatus::Queued);
    assert_eq!(job.timeout_at.to_rfc3339(), "2026-10-15T03:36:00+00:00");
    assert_eq!(
        job.payload.get("recording_id").and_then(|v| v.as_str()),
        Some("rec_42")
    );

    // Not yet pinned to a machine, nothing finished: absent means None, which
    // is the distinction the dispatcher relies on.
    assert!(job.device_id.is_none(), "no machine has leased it yet");
    assert!(job.result_ref.is_none());
    assert!(job.finished_at.is_none());
    assert!(job.seq_last.is_none());
}

#[test]
fn a_finished_job_survives_a_round_trip_without_losing_a_field() {
    let job: EdgeJob = serde_json::from_str(SUCCEEDED).expect("the sample must parse");

    let reserialised = serde_json::to_value(&job).expect("a parsed job must serialise");
    let original: serde_json::Value =
        serde_json::from_str(SUCCEEDED).expect("the sample must be valid JSON");

    assert_eq!(
        reserialised, original,
        "a field was dropped or renamed between the wire and the struct",
    );
}

/// The deliberate hole in the vocabulary (ADR-0066 §7, ADR-0067): no
/// interpreter is installed on a user machine, so deterministic operations run
/// on the cluster and `op` is not a thing a workstation can be asked to do.
#[test]
fn the_op_kind_is_refused_inside_a_job() {
    let raw = DISPATCHED.replace("\"replay_web\"", "\"op\"");

    let error = serde_json::from_str::<EdgeJob>(&raw)
        .expect_err("`op` must not deserialise into an EdgeJob");

    let message = error.to_string();
    assert!(message.contains("unknown variant"), "{message}");
    assert!(message.contains("op"), "{message}");
    assert!(message.contains("replay_web"), "{message}");
}

#[test]
fn the_op_kind_is_refused_on_its_own() {
    serde_json::from_str::<EdgeJobKind>("\"op\"").expect_err("`op` is not an edge job kind");
}

/// Compile-time guard: the match below has no `_` arm, so regenerating the
/// contract with another kind (`op` returning, say) stops this file compiling
/// and the task has to deal with it deliberately. The three run-less kinds of
/// spec teach-recorded-workflow-e2e (D-6, D-11) were added that way.
#[test]
fn every_kind_has_exactly_one_wire_name() {
    let kinds = [
        EdgeJobKind::ReplayWeb,
        EdgeJobKind::RecordWeb,
        EdgeJobKind::FileRead,
        EdgeJobKind::FileWrite,
        EdgeJobKind::DesktopAction,
        EdgeJobKind::ReplayTest,
        EdgeJobKind::SessionProbe,
        EdgeJobKind::OpenLogin,
        EdgeJobKind::FileList,
        EdgeJobKind::FileUpload,
        EdgeJobKind::FileMove,
    ];

    for kind in kinds {
        let wire = serde_json::to_string(&kind).expect("a kind must serialise");
        let expected = match kind {
            EdgeJobKind::ReplayWeb => "\"replay_web\"",
            EdgeJobKind::RecordWeb => "\"record_web\"",
            EdgeJobKind::FileRead => "\"file_read\"",
            EdgeJobKind::FileWrite => "\"file_write\"",
            EdgeJobKind::DesktopAction => "\"desktop_action\"",
            EdgeJobKind::ReplayTest => "\"replay_test\"",
            EdgeJobKind::SessionProbe => "\"session_probe\"",
            EdgeJobKind::OpenLogin => "\"open_login\"",
            EdgeJobKind::FileList => "\"file_list\"",
            EdgeJobKind::FileUpload => "\"file_upload\"",
            EdgeJobKind::FileMove => "\"file_move\"",
        };
        assert_eq!(wire, expected);
        assert_eq!(kind.to_string(), expected.trim_matches('"'));
    }
}

/// The schema's `pattern` has to survive codegen, or a malformed id reaches the
/// database as an ordinary string.
#[test]
fn an_id_that_breaks_its_pattern_is_refused() {
    for (field, bad) in [
        ("\"ej_9f1c2d3e4a5b\"", "\"not-a-job-id\""),
        ("\"dev_7c4ab9e1\"", "\"DEV_UPPERCASE\""),
    ] {
        let raw = SUCCEEDED.replace(field, bad);
        assert!(
            serde_json::from_str::<EdgeJob>(&raw).is_err(),
            "{bad} must not be accepted",
        );
    }
}

/// `additionalProperties: false` in the contract must stay a closed door in
/// Rust too: an unexpected key is a sign the two sides disagree, and silently
/// ignoring it is how that disagreement goes unnoticed.
#[test]
fn an_unknown_field_is_refused() {
    let raw = DISPATCHED.replace("\"status\":", "\"priority\": 9, \"status\":");

    let error =
        serde_json::from_str::<EdgeJob>(&raw).expect_err("an unknown field must be refused");

    assert!(error.to_string().contains("priority"), "{error}");
}

/// A run-less job (spec teach-recorded-workflow-e2e D-6/D-11/R-20) as the core
/// emits it: `run_id` carries the correlation id, the profile names the Chrome
/// profile the machine must use. The gateway forwards it as is (D-15 "gateway
/// chuyển nguyên"), so every new member must survive a round trip untouched.
const TEST_REPLAY: &str = r#"{
  "created_at": "2026-10-21T03:21:00Z",
  "job_id": "ej_0a1b2c3d4e5f",
  "kind": "replay_test",
  "payload": { "recording_id": "rec_42", "level": 2 },
  "profile": {
    "key": "3b1f8d2c4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e",
    "label": "Chi nhánh 2",
    "mode": "isolated"
  },
  "run_id": "etr_0123456789abcdef",
  "status": "queued",
  "step_id": "fetch_0",
  "test_replay_id": "etr_0123456789abcdef",
  "timeout_at": "2026-10-21T03:36:00Z"
}"#;

#[test]
fn the_run_less_kinds_and_their_profile_survive_a_round_trip() {
    for (kind, correlation) in [
        ("replay_test", "test_replay_id"),
        ("session_probe", "probe_id"),
        ("open_login", "probe_id"),
    ] {
        let raw = if correlation == "probe_id" {
            TEST_REPLAY
                .replace("\"replay_test\"", &format!("\"{kind}\""))
                .replace("etr_0123456789abcdef", "dsp_0123456789abcdef")
                .replace("\"test_replay_id\"", "\"probe_id\"")
        } else {
            TEST_REPLAY.to_owned()
        };
        let job: EdgeJob = serde_json::from_str(&raw).expect("the sample must parse");
        assert_eq!(job.kind.to_string(), kind);
        let profile = job.profile.as_ref().expect("profile travels with the job");
        assert_eq!(profile.mode.to_string(), "isolated");

        let reserialised = serde_json::to_value(&job).expect("must serialise");
        let original: serde_json::Value = serde_json::from_str(&raw).expect("valid JSON");
        assert_eq!(
            reserialised, original,
            "{kind}: a member was lost in transit"
        );
    }
}

/// The profile key is a sha256 hex, never an account name (R-20, D-16): the
/// generated pattern must still refuse anything else.
#[test]
fn a_profile_key_that_is_not_a_hash_is_refused() {
    let raw = TEST_REPLAY.replace(
        "3b1f8d2c4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e",
        "ketoan.danang",
    );
    assert!(serde_json::from_str::<EdgeJob>(&raw).is_err());
}
