//! `profiles.rs` — which profile a job names, where it lives, and how a
//! registering connection is mapped to it (spec teach-recorded-workflow-e2e R-20).

use super::*;

pub(crate) const KEY: &str = "3b1f8d2c4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e";

fn temp_root(label: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("cowork-profiles-{label}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    dir
}

fn job(kind: &str, profile: Option<serde_json::Value>) -> EdgeJob {
    let mut value = serde_json::json!({
        "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_1", "step_id": "fetch_0__device[1]",
        "kind": kind, "payload": {}, "status": "queued",
        "timeout_at": "2026-12-31T00:00:00Z",
    });
    if let Some(profile) = profile {
        value["profile"] = profile;
    }
    serde_json::from_value(value).expect("contract job")
}

#[test]
fn a_profile_key_is_exactly_a_lower_case_sha256() {
    assert!(is_profile_key(KEY));
    assert!(!is_profile_key(&KEY.to_uppercase()));
    assert!(!is_profile_key(&KEY[..63]));
    assert!(!is_profile_key("../../../../etc/passwd"));
    assert!(!is_profile_key("ketoan.danang"));
}

#[test]
fn a_browser_kind_without_a_profile_is_refused_not_guessed() {
    // RED when the absent arm falls back to Default: an isolated row's job from
    // a confused server would run in the person's own (other) account.
    for kind in ["replay_web", "replay_test", "session_probe", "open_login"] {
        assert_eq!(
            job_profile(&job(kind, None)),
            Err(PROFILE_MISSING),
            "{kind}"
        );
    }
    let recording = job_profile(&job("record_web", None)).expect("record_web needs none");
    assert_eq!(recording.slot, ProfileSlot::Default);
}

#[test]
fn mode_and_key_must_agree() {
    let isolated = serde_json::json!({ "mode": "isolated", "key": KEY, "label": "  Đà Nẵng " });
    let profile = job_profile(&job("replay_web", Some(isolated))).expect("isolated");
    assert_eq!(profile.slot, ProfileSlot::Isolated(KEY.into()));
    assert_eq!(profile.label.as_deref(), Some("Đà Nẵng"));

    let no_key = serde_json::json!({ "mode": "isolated" });
    assert_eq!(
        job_profile(&job("replay_web", Some(no_key))),
        Err(PROFILE_MISSING)
    );
    let default_with_key = serde_json::json!({ "mode": "default", "key": KEY });
    assert_eq!(
        job_profile(&job("replay_web", Some(default_with_key))),
        Err(PROFILE_MISSING)
    );
    let default = serde_json::json!({ "mode": "default" });
    let profile = job_profile(&job("open_login", Some(default))).expect("default");
    assert_eq!(profile.slot, ProfileSlot::Default);
}

#[cfg(unix)]
#[test]
fn a_profile_directory_is_owner_only_one_per_key_and_deletable() {
    use std::os::unix::fs::PermissionsExt as _;
    let store = ProfileStore::new(temp_root("ensure"));
    let dir = store.ensure(KEY).expect("created");
    assert_eq!(dir, store.root().join(KEY));
    let mode = std::fs::metadata(&dir).unwrap().permissions().mode() & 0o777;
    assert_eq!(mode, 0o700, "a profile holds session cookies");
    let root_mode = std::fs::metadata(store.root())
        .unwrap()
        .permissions()
        .mode()
        & 0o777;
    assert_eq!(root_mode, 0o700);
    // Idempotent, and listed.
    store.ensure(KEY).expect("again");
    std::fs::create_dir_all(store.root().join("not-a-key")).unwrap();
    assert_eq!(store.keys(), vec![KEY.to_string()]);

    store.delete(KEY).expect("deleted");
    assert!(!dir.exists());
    store.delete(KEY).expect("deleting nothing is not an error");
    let _ = std::fs::remove_dir_all(store.root());
}

#[test]
fn a_key_that_is_not_a_hash_never_becomes_a_path() {
    let store = ProfileStore::new(temp_root("traversal"));
    assert_eq!(store.dir_for("../outside"), Err(PROFILE_MISSING));
    assert!(store.ensure("../outside").is_err());
    assert!(store.delete("..").is_err());
}

#[test]
fn a_registering_browser_maps_to_its_profile_the_default_or_nowhere() {
    let store = ProfileStore::new(temp_root("slot"));
    store.ensure(KEY).expect("created");
    let isolated = store.root().join(KEY);
    assert_eq!(
        store.slot_of(Some(&isolated)),
        ProfileSlot::Isolated(KEY.into())
    );
    // The person's own Chrome (no flag) is the default profile.
    assert_eq!(store.slot_of(None), ProfileSlot::Default);
    // RED when a directory the host cannot place falls back to Default (review
    // CW-2): another directory, a nested one, a key outside the root.
    assert_eq!(
        store.slot_of(Some(Path::new("/tmp/some-chrome"))),
        ProfileSlot::Unidentified
    );
    let nested = isolated.join(KEY);
    assert_eq!(store.slot_of(Some(&nested)), ProfileSlot::Unidentified);
    let elsewhere = std::env::temp_dir().join(KEY);
    assert_eq!(store.slot_of(Some(&elsewhere)), ProfileSlot::Unidentified);
    let _ = std::fs::remove_dir_all(store.root());
}

#[test]
fn a_hello_that_could_not_read_its_browser_is_never_the_default_profile() {
    let store = ProfileStore::new(temp_root("hello"));
    store.ensure(KEY).expect("created");
    let hello = |v: serde_json::Value| hello_slot(Some(&store), &v);
    assert_eq!(
        hello(serde_json::json!({"launcher_read": true, "user_data_dir": null})),
        ProfileSlot::Default
    );
    let dir = store.root().join(KEY);
    assert_eq!(
        hello(serde_json::json!({"launcher_read": true, "user_data_dir": dir.to_str().unwrap()})),
        ProfileSlot::Isolated(KEY.into())
    );
    // RED when `launcher_read: false` (or a hello that does not say) maps to Default.
    assert_eq!(
        hello(serde_json::json!({"launcher_read": false, "user_data_dir": null})),
        ProfileSlot::Unidentified
    );
    assert_eq!(
        hello(serde_json::json!({"user_data_dir": null})),
        ProfileSlot::Unidentified
    );
    // No profiles root known: a named directory cannot be placed either.
    assert_eq!(
        hello_slot(
            None,
            &serde_json::json!({"launcher_read": true, "user_data_dir": "/x"})
        ),
        ProfileSlot::Unidentified
    );
    let _ = std::fs::remove_dir_all(store.root());
}

#[cfg(unix)]
#[test]
fn a_symlink_in_place_of_a_profile_is_refused_not_followed() {
    // RED when `ensure` chmods through a planted symlink (review CW-8).
    let store = ProfileStore::new(temp_root("symlink"));
    std::fs::create_dir_all(store.root()).unwrap();
    let target = temp_root("symlink-target");
    std::fs::create_dir_all(&target).unwrap();
    std::os::unix::fs::symlink(&target, store.root().join(KEY)).unwrap();
    assert_eq!(
        store.ensure(KEY),
        Err("profile_dir:not_a_directory".to_string())
    );
    let _ = std::fs::remove_dir_all(store.root());
    let _ = std::fs::remove_dir_all(&target);
}

#[test]
fn the_flag_is_read_back_from_a_command_line_with_spaces_in_the_path() {
    // RED when the value is cut at the first space: macOS app data lives under
    // "Application Support", and the isolated row would register as default.
    let line = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome \
                --user-data-dir=/Users/an/Library/Application Support/vn.frt.raicowork/chrome-profiles/abc \
                --no-first-run --no-default-browser-check\n";
    assert_eq!(
        user_data_dir_from_command_line(line),
        Some(PathBuf::from(
            "/Users/an/Library/Application Support/vn.frt.raicowork/chrome-profiles/abc"
        ))
    );
    assert_eq!(
        user_data_dir_from_command_line("/usr/bin/chrome --flag"),
        None
    );
    let argv = ["chrome".to_string(), "--user-data-dir=/p/x y".to_string()];
    assert_eq!(
        user_data_dir_from_argv(&argv),
        Some(PathBuf::from("/p/x y"))
    );
    assert_eq!(
        user_data_dir_from_argv(&["--user-data-dir=".to_string()]),
        None
    );
}
