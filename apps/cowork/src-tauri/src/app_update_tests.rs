//! Unit tests of `app_update`: the decision, the state machine, the request
//! shape and the link check. Everything here is pure; the network half is the
//! core's (`services/tests/test_cowork_releases*.py`).

use std::time::{Duration, Instant};

use serde_json::json;

use super::*;
use crate::auth::AuthError;
use crate::http::HttpError;

fn latest(update_available: bool, is_force: bool) -> serde_json::Value {
    json!({
        "platform": "macos",
        "version_id": "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304",
        "version": "1.0.3",
        "version_code": 9,
        "release_notes": "  Sửa lỗi đăng nhập  ",
        "is_force": is_force,
        "show_popup": false,
        "update_available": update_available,
    })
}

fn offer(force: bool) -> Outcome {
    parse_latest(&latest(true, force), "macos")
}

#[test]
fn the_check_interval_is_the_agreed_fifteen_minutes() {
    assert_eq!(CHECK_INTERVAL, Duration::from_secs(900));
    assert!(WATCH_TICK < CHECK_INTERVAL);
}

#[test]
fn the_platform_matches_the_build_target() {
    let expected = if cfg!(target_os = "macos") {
        Some("macos")
    } else if cfg!(target_os = "windows") {
        Some("windows")
    } else if cfg!(target_os = "ios") {
        Some("ios")
    } else if cfg!(target_os = "android") {
        Some("android")
    } else {
        None
    };
    assert_eq!(platform(), expected);
}

#[test]
fn the_query_carries_the_build_code_only_when_there_is_one() {
    assert_eq!(
        latest_query("ios", "1.0.2", Some(8)),
        vec![
            ("platform", "ios".to_string()),
            ("current_version", "1.0.2".to_string()),
            ("current_code", "8".to_string()),
        ]
    );
    // A local build has no code: the core then compares semver (§Design 3).
    let local = latest_query("macos", "1.0.2", None);
    assert_eq!(local.len(), 2);
    assert!(local.iter().all(|(k, _)| *k != "current_code"));
}

#[test]
fn the_build_code_is_an_integer_or_absent() {
    assert_eq!(parse_build_code(None), None);
    assert_eq!(parse_build_code(Some("28")), Some(28));
    assert_eq!(parse_build_code(Some(" 28 ")), Some(28));
    assert_eq!(parse_build_code(Some("abc")), None);
    assert_eq!(parse_build_code(Some("")), None);
    // Whatever build.rs embedded parses (it refuses non-integers).
    assert_eq!(build_code().is_some(), BUILD_CODE.is_some());
}

#[test]
fn the_endpoints_sit_under_the_core_api_prefix() {
    let config = crate::http::HostConfig::new("https://ci-agentos.frt.vn/api").unwrap();
    assert_eq!(
        config.endpoint(&LATEST_SEGMENTS).unwrap().as_str(),
        "https://ci-agentos.frt.vn/api/cowork/releases/latest"
    );
    assert_eq!(
        config.endpoint(&link_segments("3a25-ab")).unwrap().as_str(),
        "https://ci-agentos.frt.vn/api/cowork/releases/3a25-ab/download-link"
    );
}

#[test]
fn an_offer_is_parsed_with_trimmed_notes() {
    match offer(false) {
        Outcome::Offer(found) => {
            assert_eq!(found.version, "1.0.3");
            assert_eq!(found.version_id, "3a2519c9-0ff2-5a27-3e5d-5dcce22dd304");
            assert_eq!(found.notes.as_deref(), Some("Sửa lỗi đăng nhập"));
            assert!(!found.force);
        }
        other => panic!("expected an offer, got {other:?}"),
    }
    assert!(matches!(
        offer(true),
        Outcome::Offer(Offer { force: true, .. })
    ));
}

#[test]
fn no_update_available_is_up_to_date_even_with_a_null_release() {
    assert_eq!(
        parse_latest(&latest(false, true), "macos"),
        Outcome::UpToDate
    );
    // App Center has no build yet for this platform (§Design 3 second example).
    let empty = json!({"platform": "windows", "version_id": null, "version": null,
        "version_code": null, "release_notes": null, "is_force": false,
        "show_popup": false, "update_available": false});
    assert_eq!(parse_latest(&empty, "windows"), Outcome::UpToDate);
}

#[test]
fn a_broken_answer_fails_loud_instead_of_showing_a_blank_offer() {
    let bad = |patch: serde_json::Value| {
        let mut body = latest(true, false);
        for (k, v) in patch.as_object().unwrap() {
            body[k] = v.clone();
        }
        parse_latest(&body, "macos")
    };
    let code = |outcome: Outcome| match outcome {
        Outcome::Failed(err) => err.to_string(),
        other => panic!("expected a failure, got {other:?}"),
    };
    assert_eq!(
        code(bad(json!({"version_id": null}))),
        "update_bad_response:version_id"
    );
    assert_eq!(
        code(bad(json!({"version_id": "../x"}))),
        "update_bad_response:version_id"
    );
    assert_eq!(
        code(bad(json!({"version": "  "}))),
        "update_bad_response:version"
    );
    assert_eq!(
        code(bad(json!({"platform": "ios"}))),
        "update_bad_response:platform"
    );
    assert_eq!(
        code(bad(json!({"update_available": "yes"}))),
        "update_bad_response:shape"
    );
    assert_eq!(
        code(parse_latest(&json!([]), "macos")),
        "update_bad_response:shape"
    );
}

#[test]
fn no_session_is_idle_not_an_error() {
    assert_eq!(classify(&IpcError::NotAuthenticated), Outcome::SignedOut);
    assert_eq!(
        classify(&IpcError::Auth(AuthError::SessionExpired(
            "invalid_grant".into()
        ))),
        Outcome::SignedOut
    );
    let unauthorized = HttpError::Status {
        status: 401,
        detail: "-".into(),
    };
    assert_eq!(classify(&IpcError::Http(unauthorized)), Outcome::SignedOut);
}

#[test]
fn core_failures_keep_their_code_for_the_support_line() {
    let not_configured = HttpError::Status {
        status: 503,
        detail: "cowork_release_not_configured".into(),
    };
    assert_eq!(
        classify(&IpcError::Http(not_configured)),
        Outcome::Failed(UpdateError::Check(
            "status_503:cowork_release_not_configured".into()
        ))
    );
    let source = HttpError::Status {
        status: 502,
        detail: "cowork_release_source_failed".into(),
    };
    assert!(matches!(
        classify(&IpcError::Http(source)),
        Outcome::Failed(UpdateError::Check(d)) if d.contains("cowork_release_source_failed")
    ));
    let forbidden = HttpError::Status {
        status: 403,
        detail: "-".into(),
    };
    assert!(matches!(
        classify(&IpcError::Http(forbidden)),
        Outcome::Failed(_)
    ));
    // A realm that is down is a failure, not a sign-out.
    let realm = IpcError::Auth(AuthError::Token("connect".into()));
    assert!(matches!(
        classify(&realm),
        Outcome::Failed(UpdateError::Check(_))
    ));
    let long = HttpError::Transport("x".repeat(500));
    match classify(&IpcError::Http(long)) {
        Outcome::Failed(UpdateError::Check(d)) => assert_eq!(d.chars().count(), 160),
        other => panic!("{other:?}"),
    }
}

#[test]
fn status_starts_unchecked_and_idle() {
    let state = UpdateState::new("1.0.2");
    let status = state.status();
    assert_eq!(status.stage, STAGE_IDLE);
    assert_eq!(status.current_version, "1.0.2");
    assert!(!status.checked);
    assert_eq!(state.offer(), None);
}

#[test]
fn an_offer_becomes_available_and_force_becomes_required() {
    let state = UpdateState::new("1.0.2");
    assert_eq!(state.begin_check().unwrap().stage, STAGE_CHECKING);
    let available = state.apply(offer(false));
    assert_eq!(available.stage, STAGE_AVAILABLE);
    assert_eq!(available.available_version.as_deref(), Some("1.0.3"));
    assert!(available.checked);

    let state = UpdateState::new("1.0.2");
    let required = state.apply(offer(true));
    assert_eq!(required.stage, STAGE_REQUIRED);
    assert!(state.offer().unwrap().force);
}

#[test]
fn a_pending_offer_does_not_flicker_while_rechecking() {
    let state = UpdateState::new("1.0.2");
    state.apply(offer(true));
    assert_eq!(
        state.begin_check(),
        None,
        "the lock must not drop to 'checking'"
    );
    assert_eq!(state.status().stage, STAGE_REQUIRED);
}

#[test]
fn a_failed_check_or_sign_out_never_lifts_a_force_lock() {
    let state = UpdateState::new("1.0.2");
    state.apply(offer(true));
    let failed = state.apply(Outcome::Failed(UpdateError::Check("transport:x".into())));
    assert_eq!(failed.stage, STAGE_REQUIRED);
    assert_eq!(
        failed.detail.as_deref(),
        Some("update_check_failed:transport:x")
    );
    let signed_out = state.apply(Outcome::SignedOut);
    assert_eq!(signed_out.stage, STAGE_REQUIRED);
    assert_eq!(signed_out.detail, None);
    assert!(state.offer().is_some());
}

#[test]
fn only_the_core_saying_up_to_date_withdraws_an_offer() {
    let state = UpdateState::new("1.0.2");
    state.apply(offer(false));
    let current = state.apply(Outcome::UpToDate);
    assert_eq!(current.stage, STAGE_IDLE);
    assert_eq!(current.available_version, None);
    assert_eq!(current.notes, None);
    assert_eq!(state.offer(), None);
}

#[test]
fn without_an_offer_failure_is_error_and_no_session_is_idle() {
    let state = UpdateState::new("1.0.2");
    state.begin_check();
    let failed = state.apply(Outcome::Failed(UpdateError::BadResponse("shape")));
    assert_eq!(failed.stage, STAGE_ERROR);
    assert_eq!(failed.detail.as_deref(), Some("update_bad_response:shape"));
    state.begin_check();
    let idle = state.apply(Outcome::SignedOut);
    assert_eq!(idle.stage, STAGE_IDLE);
    assert_eq!(idle.detail, None);
    assert!(!idle.checked, "no check reached the core yet");
}

#[test]
fn the_status_payload_carries_no_link_and_no_release_id() {
    let state = UpdateState::new("1.0.2");
    state.apply(offer(true));
    let payload = serde_json::to_string(&state.status()).unwrap();
    for leaked in ["http", "url", "3a2519c9", "version_id"] {
        assert!(
            !payload.contains(leaked),
            "status leaked {leaked}: {payload}"
        );
    }
}

#[test]
fn https_links_are_accepted_on_every_platform() {
    let body = json!({"url": "https://download.frt.vn/cowork/rai-cowork-1.0.3.zip?sig=abc"});
    for ios in [false, true] {
        assert_eq!(
            download_link(&body, ios).unwrap().host_str(),
            Some("download.frt.vn")
        );
    }
}

#[test]
fn other_schemes_and_credentials_are_rejected() {
    let rejected = |raw: &str, ios: bool| download_link(&json!({"url": raw}), ios).unwrap_err();
    assert_eq!(
        rejected("http://download.frt.vn/a.zip", true),
        UpdateError::LinkRejected("scheme")
    );
    assert_eq!(
        rejected("file:///etc/passwd", true),
        UpdateError::LinkRejected("scheme")
    );
    assert_eq!(
        rejected("javascript:alert(1)", true),
        UpdateError::LinkRejected("scheme")
    );
    assert_eq!(
        rejected("rai-cowork://teach?id=x", true),
        UpdateError::LinkRejected("scheme")
    );
    assert_eq!(
        rejected("https://user:pw@download.frt.vn/a.zip", false),
        UpdateError::LinkRejected("credentials")
    );
    assert_eq!(
        rejected("https://a b", false),
        UpdateError::LinkRejected("shape")
    );
    assert_eq!(
        rejected("not a url", false),
        UpdateError::LinkRejected("shape")
    );
    assert_eq!(
        download_link(&json!({}), false).unwrap_err(),
        UpdateError::LinkRejected("no_url")
    );
    let long = format!("https://download.frt.vn/{}", "a".repeat(MAX_LINK_LEN));
    assert_eq!(rejected(&long, false), UpdateError::LinkRejected("shape"));
}

#[test]
fn itms_services_is_ios_only_and_must_point_at_an_https_manifest() {
    let good =
        "itms-services://?action=download-manifest&url=https://download.frt.vn/m/manifest.plist";
    assert!(download_link(&json!({"url": good}), true).is_ok());
    assert_eq!(
        download_link(&json!({"url": good}), false).unwrap_err(),
        UpdateError::LinkRejected("itms_not_ios")
    );
    let rejected = |raw: &str| download_link(&json!({"url": raw}), true).unwrap_err();
    assert_eq!(
        rejected("itms-services://?action=download-manifest&url=http://download.frt.vn/m.plist"),
        UpdateError::LinkRejected("itms_manifest")
    );
    assert_eq!(
        rejected("itms-services://?action=install&url=https://download.frt.vn/m.plist"),
        UpdateError::LinkRejected("itms_manifest")
    );
    assert_eq!(
        rejected("itms-services://evil.example/?action=download-manifest&url=https://d.frt.vn/m"),
        UpdateError::LinkRejected("itms_manifest")
    );
    assert_eq!(
        rejected("itms-services://?action=download-manifest&url=https://a.vn/m&url=https://b.vn/m"),
        UpdateError::LinkRejected("itms_param")
    );
    assert_eq!(
        rejected("itms-services://?action=download-manifest&url=https://a.vn/m&x=1"),
        UpdateError::LinkRejected("itms_param")
    );
}

#[test]
fn a_check_is_due_on_open_every_interval_and_right_after_sign_in() {
    let start = Instant::now();
    assert!(check_due(None, start, false, false));
    let soon = start + WATCH_TICK;
    assert!(!check_due(Some(start), soon, true, false));
    assert!(
        !check_due(Some(start), soon, false, true),
        "still signed out"
    );
    assert!(check_due(Some(start), soon, true, true), "just signed in");
    assert!(check_due(Some(start), start + CHECK_INTERVAL, true, false));
}

#[test]
fn update_errors_serialize_as_stable_code_strings() {
    assert_eq!(
        serde_json::to_string(&UpdateError::LinkRejected("scheme")).unwrap(),
        "\"update_link_rejected:scheme\""
    );
    assert_eq!(UpdateError::NothingPending.code(), "update_nothing_pending");
    assert_eq!(UpdateError::Open("x".into()).code(), "update_open_failed");
    assert_eq!(
        UpdateError::UnsupportedPlatform.code(),
        "update_unsupported_platform"
    );
}

#[test]
fn release_notes_are_bounded_and_control_free() {
    assert_eq!(sanitize_notes(None), None);
    assert_eq!(sanitize_notes(Some("   ")), None);
    assert_eq!(
        sanitize_notes(Some("một\nhai\rba\u{0}")).as_deref(),
        Some("một\nhaiba")
    );
    let long = "x".repeat(MAX_NOTES_LEN * 3);
    assert_eq!(
        sanitize_notes(Some(&long)).unwrap().chars().count(),
        MAX_NOTES_LEN
    );
}

#[test]
fn a_409_on_the_link_means_the_offer_is_stale_and_nothing_else_does() {
    let stale = HttpError::Status {
        status: 409,
        detail: "cowork_release_version_not_latest".into(),
    };
    assert!(offer_is_stale(&stale));
    for status in [401, 403, 502, 503] {
        let other = HttpError::Status {
            status,
            detail: "-".into(),
        };
        assert!(!offer_is_stale(&other), "{status}");
    }
    assert!(!offer_is_stale(&HttpError::Transport("down".into())));
}
