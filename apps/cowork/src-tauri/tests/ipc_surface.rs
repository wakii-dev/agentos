//! B-P0-5 guard rails as a test, so they cannot be loosened quietly.
//!
//! The things asserted here are *configuration*, which is exactly the kind of
//! fact that regresses without anyone noticing: a CSP relaxed "just to debug", a
//! `withGlobalTauri` flipped to true to make a console session easier, an
//! approval command added to the handler. Each assertion below is red when the
//! corresponding line is removed from `tauri.conf.json`, `capabilities/*.json`
//! or `build.rs`.
//!
//! Scope note: this reads the shipped config files rather than a Tauri runtime —
//! the runtime behaviour (XSS fixture cannot reach IPC) is the Playwright gate
//! `--project=cowork --grep csp` in T-8. These two are complementary: config here,
//! behaviour there.

use std::fs;
use std::path::{Path, PathBuf};

use serde_json::Value;

fn manifest_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn read_json(rel: &str) -> Value {
    let path = manifest_dir().join(rel);
    let text = fs::read_to_string(&path).unwrap_or_else(|e| panic!("read {}: {e}", path.display()));
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("parse {}: {e}", path.display()))
}

fn read_text(rel: &str) -> String {
    let path = manifest_dir().join(rel);
    fs::read_to_string(&path).unwrap_or_else(|e| panic!("read {}: {e}", path.display()))
}

/// Every `#[tauri::command]` name declared in `build.rs`'s `AppManifest::commands`.
fn build_time_commands() -> Vec<String> {
    let text = read_text("build.rs");
    let start = text
        .find("commands(&[")
        .expect("build.rs must pin the IPC surface via AppManifest::commands");
    let rest = &text[start + "commands(&[".len()..];
    let end = rest.find(']').expect("unterminated commands(&[…]) in build.rs");
    rest[..end]
        .split(',')
        .map(|part| part.trim().trim_matches('"').to_string())
        .filter(|part| !part.is_empty())
        .collect()
}

#[test]
fn identifier_and_product_name_are_the_agreed_ones() {
    let config = read_json("tauri.conf.json");
    assert_eq!(
        config["identifier"], "vn.frt.raicowork",
        "the bundle identifier is also the OS-level key for the updater, the \
         keychain entry and the native-messaging host registry key — changing it \
         orphans installed clients"
    );
    assert_eq!(config["productName"], "RAI Cowork");
}

#[test]
fn global_tauri_injection_is_off() {
    let config = read_json("tauri.conf.json");
    assert_eq!(
        config["app"]["withGlobalTauri"],
        Value::Bool(false),
        "withGlobalTauri exposes window.__TAURI__ to every script in the webview, \
         which hands an injected script the whole IPC surface (B-P0-5)"
    );
}

#[test]
fn csp_allows_no_inline_and_no_remote_script() {
    let config = read_json("tauri.conf.json");
    let csp = &config["app"]["security"]["csp"];
    assert!(csp.is_object(), "CSP must be configured, not left to default");

    let script_src = csp["script-src"]
        .as_str()
        .expect("script-src must be set explicitly");
    assert_eq!(script_src, "'self'");
    assert!(!script_src.contains("unsafe-inline"));
    assert!(!script_src.contains("unsafe-eval"));
    assert!(!script_src.contains("http"), "no remote script origin");

    assert_eq!(csp["default-src"].as_str(), Some("'self'"));
    assert_eq!(csp["object-src"].as_str(), Some("'none'"));
    assert_eq!(csp["frame-ancestors"].as_str(), Some("'none'"));

    // The IPC channel itself must stay reachable or the app cannot talk to the
    // host at all — this is the one origin the webview is allowed to connect to.
    let connect_src = csp["connect-src"].as_str().unwrap_or_default();
    assert!(connect_src.contains("ipc:"), "connect-src must keep ipc:");
    assert!(
        !connect_src.contains("https://") && !connect_src.contains("wss://"),
        "the webview must not reach the network directly; the host owns the WSS \
         channel (ADR-0066) so a token never has to live in the webview"
    );
}

#[test]
fn deep_link_scheme_is_registered_for_pairing() {
    let config = read_json("tauri.conf.json");
    let schemes = config["plugins"]["deep-link"]["desktop"]["schemes"]
        .as_array()
        .expect("deep-link desktop schemes must be configured");
    assert!(
        schemes.iter().any(|s| s == "rai-cowork"),
        "pairing arrives as rai-cowork://pair?code=… (ADR-0066 §3); got {schemes:?}"
    );
}

#[test]
fn each_window_gets_its_own_capability() {
    let config = read_json("tauri.conf.json");

    let windows: Vec<&str> = config["app"]["windows"]
        .as_array()
        .expect("windows must be declared")
        .iter()
        .map(|w| w["label"].as_str().expect("every window needs a label"))
        .collect();
    assert!(windows.contains(&"main"));
    assert!(
        windows.contains(&"approval"),
        "approval is a separate host-owned window, not a modal inside the main \
         webview (B-P0-5)"
    );

    let declared: Vec<&str> = config["app"]["security"]["capabilities"]
        .as_array()
        .expect("capabilities must be listed explicitly, not globbed")
        .iter()
        .map(|c| c.as_str().expect("capability references are strings"))
        .collect();
    assert_eq!(declared, vec!["cowork-main", "cowork-approval"]);

    let main = read_json("capabilities/main.json");
    let approval = read_json("capabilities/approval.json");
    assert_eq!(main["windows"], serde_json::json!(["main"]));
    assert_eq!(approval["windows"], serde_json::json!(["approval"]));
    assert!(
        !main["windows"]
            .as_array()
            .unwrap()
            .iter()
            .any(|w| w == "approval"),
        "a shared capability would let one window borrow the other's permissions"
    );

    // The approval window exists to show a decision, so it must not carry any
    // app command at all (app-level permissions are the unprefixed `allow-…`).
    let approval_permissions: Vec<&str> = approval["permissions"]
        .as_array()
        .expect("approval capability must list permissions")
        .iter()
        .map(|p| p.as_str().unwrap_or_default())
        .collect();
    for permission in &approval_permissions {
        assert!(
            !permission.starts_with("allow-") && !permission.starts_with("deny-"),
            "approval window must hold no app command permission, found {permission}"
        );
    }
}

#[test]
fn no_approval_command_exists_anywhere_in_the_ipc_surface() {
    for forbidden in cowork::FORBIDDEN_IPC_COMMANDS {
        assert!(
            !cowork::IPC_COMMANDS.contains(forbidden),
            "{forbidden} must never be callable from the webview (B-P0-5)"
        );
        assert!(
            !build_time_commands().iter().any(|c| c == forbidden),
            "{forbidden} must not get an allow-… permission generated at build time"
        );

        let src = manifest_dir().join("src");
        for entry in walk(&src) {
            let text = fs::read_to_string(&entry).unwrap_or_default();
            assert!(
                !text.contains(&format!("fn {forbidden}")),
                "{} declares {forbidden}; approval belongs to the host's native \
                 window, never to an IPC command",
                entry.display()
            );
        }
    }
}

#[test]
fn build_time_allowlist_matches_the_registered_handler() {
    let declared = build_time_commands();
    let registered: Vec<String> = cowork::IPC_COMMANDS.iter().map(|c| c.to_string()).collect();
    assert_eq!(
        declared, registered,
        "build.rs and cowork::IPC_COMMANDS are two halves of one allowlist: if \
         they drift, a command is either unreachable (no permission) or \
         unaudited (no entry in the list this repo reviews)"
    );

    let lib = read_text("src/lib.rs");
    for command in &registered {
        assert!(
            lib.contains(&format!("ipc::{command}")),
            "{command} is allowlisted but never passed to generate_handler!"
        );
    }
}

fn walk(dir: &Path) -> Vec<PathBuf> {
    let mut out = Vec::new();
    let Ok(entries) = fs::read_dir(dir) else {
        return out;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        if path.is_dir() {
            out.extend(walk(&path));
        } else if path.extension().is_some_and(|e| e == "rs") {
            out.push(path);
        }
    }
    out
}
