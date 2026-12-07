//! B-P0-5 guard rails as a test, so they cannot be loosened quietly.
//!
//! The things asserted here are *configuration*, which is exactly the kind of
//! fact that regresses without anyone noticing: a CSP relaxed "just to debug", a
//! `withGlobalTauri` flipped to true to make a console session easier, a decision
//! command handed to the main window. Each assertion below is red when the
//! corresponding line is removed from `tauri.conf.json`, `capabilities/*.json` or
//! `build.rs`.
//!
//! Changed in the Golden 2 slice (plan G-25): the surface grew from one read-only
//! command to nine, and the decision (`approvals_decide_native`) now exists — so
//! "the approval window holds no app command" became "the approval window holds
//! EXACTLY the decision, the main window holds none of it". That is a sharper
//! invariant than before, not a looser one: previously nothing asserted which
//! commands the main window may hold, and now the two capability files must match
//! `cowork::ipc`'s two command sets exactly.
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
    let end = rest
        .find(']')
        .expect("unterminated commands(&[…]) in build.rs");
    rest[..end]
        .split(',')
        .map(|part| part.trim().trim_matches('"').to_string())
        .filter(|part| !part.is_empty())
        .collect()
}

/// `approvals_decide_native` → `allow-approvals-decide-native`, the permission
/// name tauri-build generates for a command.
fn allow_permission(command: &str) -> String {
    format!("allow-{}", command.replace('_', "-"))
}

/// App-level permissions a capability grants (the unprefixed `allow-…`/`deny-…`).
fn app_permissions(capability: &Value) -> Vec<String> {
    capability["permissions"]
        .as_array()
        .expect("capability must list permissions")
        .iter()
        .filter_map(|p| p.as_str())
        .filter(|p| p.starts_with("allow-") || p.starts_with("deny-"))
        .map(|p| p.to_string())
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
    assert!(
        csp.is_object(),
        "CSP must be configured, not left to default"
    );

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
        "the webview must not reach the network directly; the host owns the \
         bearer (plan §2.9) so a token never has to live in the webview"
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
        windows.contains(&cowork::APPROVAL_WINDOW),
        "the decision happens in a separate host-owned window, not a modal \
         inside the main webview (B-P0-5)"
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
            .any(|w| w == cowork::APPROVAL_WINDOW),
        "a shared capability would let one window borrow the other's permissions"
    );
}

#[test]
fn the_decision_window_renders_its_own_view() {
    let config = read_json("tauri.conf.json");
    let approval = config["app"]["windows"]
        .as_array()
        .expect("windows must be declared")
        .iter()
        .find(|w| w["label"] == cowork::APPROVAL_WINDOW)
        .expect("approval window must be declared");
    let url = approval["url"].as_str().unwrap_or_default();
    assert!(
        url.contains("window=approval"),
        "the decision window must load its own view, not the chat view that \
         renders knowledge-base text; got {url:?}"
    );
    assert!(
        !url.starts_with("http://") && !url.starts_with("https://"),
        "the decision window must never load remote content; got {url:?}"
    );
    assert_eq!(
        approval["visible"],
        Value::Bool(false),
        "it is shown by the host when there is something to decide"
    );
}

#[test]
fn capability_grants_match_the_two_command_sets_exactly() {
    let main_granted = app_permissions(&read_json("capabilities/main.json"));
    let approval_granted = app_permissions(&read_json("capabilities/approval.json"));

    let main_expected: Vec<String> = cowork::ipc::MAIN_WINDOW_COMMANDS
        .iter()
        .map(|c| allow_permission(c))
        .collect();
    let approval_expected: Vec<String> = cowork::ipc::APPROVAL_WINDOW_COMMANDS
        .iter()
        .map(|c| allow_permission(c))
        .collect();

    assert_eq!(
        main_granted, main_expected,
        "capabilities/main.json and ipc::MAIN_WINDOW_COMMANDS are two halves of \
         one decision about what the chat window may do"
    );
    assert_eq!(approval_granted, approval_expected);
}

#[test]
fn the_main_window_cannot_take_a_decision() {
    let main_granted = app_permissions(&read_json("capabilities/main.json"));
    // A workflow approval, and (spec mcp-enablement R-13) the confirmation of a
    // form submit paused on this machine: both are decisions, both live only in
    // the host-owned window.
    // And (spec cowork-sheet-row-enrich Q1) "may Cowork read this site?".
    let decisions = vec![
        allow_permission("approvals_decide_native"),
        allow_permission("write_confirm_decide_native"),
        allow_permission("site_grant_decide_native"),
    ];
    for decision in &decisions {
        assert!(
            !main_granted.contains(decision),
            "the window that renders knowledge-base text must not be able to \
             approve a write effect (B-P0-5); granted = {main_granted:?}"
        );
    }
    // And the reverse: the decision window gets nothing else to play with.
    let approval_granted = app_permissions(&read_json("capabilities/approval.json"));
    assert_eq!(approval_granted, decisions);
}

#[test]
fn the_main_window_may_take_a_site_grant_back_but_never_give_one() {
    // Spec cowork-sheet-row-enrich R-5: listing and revoking only REDUCE what
    // Cowork may do, so they live in "Máy này"; granting stays a decision.
    let main_granted = app_permissions(&read_json("capabilities/main.json"));
    for command in ["site_grants_list", "site_grant_revoke"] {
        assert!(
            main_granted.contains(&allow_permission(command)),
            "{command}"
        );
        assert!(cowork::ipc::MAIN_WINDOW_COMMANDS.contains(&command));
        assert!(!cowork::ipc::APPROVAL_WINDOW_COMMANDS.contains(&command));
    }
    assert!(!main_granted.contains(&allow_permission("site_grant_decide_native")));
}

#[test]
fn neither_window_can_reach_the_network_or_the_disk_itself() {
    // The host owns every outbound call and the token with it. A plugin
    // permission here (http/fs/opener/shell) would be a second path out, with
    // the webview choosing the destination.
    for capability in ["capabilities/main.json", "capabilities/approval.json"] {
        let permissions: Vec<String> = read_json(capability)["permissions"]
            .as_array()
            .expect("capability must list permissions")
            .iter()
            .filter_map(|p| p.as_str().map(|s| s.to_string()))
            .collect();
        for forbidden in ["http:", "fs:", "shell:", "opener:", "store:"] {
            assert!(
                !permissions.iter().any(|p| p.starts_with(forbidden)),
                "{capability} grants {forbidden}… — the host must stay the only \
                 way out; granted = {permissions:?}"
            );
        }
    }
}

#[test]
fn the_bundle_produces_an_installable_mac_app() {
    // Golden 2 shipped with bundling OFF (only a bare binary). B asked for the
    // app to be installed on this machine, so `.app` + `.dmg` must be produced.
    let bundle = &read_json("tauri.conf.json")["bundle"];
    assert_eq!(
        bundle["active"],
        Value::Bool(true),
        "bundle.active=false yields a bare binary, not something a user installs"
    );
    let targets: Vec<&str> = bundle["targets"]
        .as_array()
        .expect("targets must be listed explicitly, not \"all\"")
        .iter()
        .map(|t| t.as_str().expect("targets are strings"))
        .collect();
    assert!(targets.contains(&"app"), "got {targets:?}");
    assert!(targets.contains(&"dmg"), "got {targets:?}");
}

#[test]
fn the_mac_app_is_ad_hoc_signed_because_apple_signing_is_a_later_task() {
    // T-21 (Apple Developer ID + notarisation) is out of scope. Ad-hoc keeps the
    // bundle launchable on this arm64 machine; the pseudo-identity "-" is the
    // documented way to ask for it. If this ever becomes a real Team ID the
    // assertion should be updated deliberately, not discovered in a build log.
    let macos = &read_json("tauri.conf.json")["bundle"]["macOS"];
    assert_eq!(
        macos["signingIdentity"].as_str(),
        Some("-"),
        "ad-hoc signature expected until T-21 provides an Apple identity"
    );
}

#[test]
fn updater_artifacts_are_produced_and_signature_checked() {
    let config = read_json("tauri.conf.json");
    assert_eq!(
        config["bundle"]["createUpdaterArtifacts"],
        Value::Bool(true),
        "without this there is no .app.tar.gz + .sig to publish, so the updater \
         has nothing to install"
    );
    // Verification is not optional (ADR-0059): the key is the release
    // channel's, never tauri.conf.json's (R-4). A channel without one yet must
    // say so explicitly (AD-1) — cowork::updater then fails `updater_not_configured`.
    match cowork::release_channel::UPDATER_PUBKEY {
        Some(pubkey) => assert!(pubkey.len() > 80, "pubkey looks truncated: {pubkey}"),
        None => assert_ne!(cowork::release_channel::NAME, "local"),
    }
}

#[test]
fn tauri_conf_names_no_update_feed_and_no_key() {
    // R-4: the feed and the key come from the release channel. The updater
    // config struct has no default for `pubkey` (updater plugin 2.14 config.rs;
    // the plugin itself is gone from the app, but the bundler still signs feed
    // artifacts until MR2 — cowork-appcenter-distribution AD-1), so the entry
    // stays as an EMPTY string; cowork-release.sh
    // passes the channel key with `tauri build --config`, which also makes the
    // CLI check that the signing key matches the channel.
    let updater = &read_json("tauri.conf.json")["plugins"]["updater"];
    assert_eq!(updater["pubkey"].as_str(), Some(""), "{updater}");
    assert!(updater.get("endpoints").is_none(), "{updater}");
    // The plugin's own TLS escape hatches stay off: the only certificate
    // exception is the sandbox build's, in http::apply_host_policy.
    for flag in [
        "dangerousAcceptInvalidCerts",
        "dangerousAcceptInvalidHostnames",
        "dangerousInsecureTransportProtocol",
    ] {
        assert!(
            updater.get(flag).is_none(),
            "plugins.updater.{flag} must not be set"
        );
    }
}

#[test]
fn the_update_feed_is_https_and_per_platform() {
    let endpoint = cowork::release_channel::UPDATER_ENDPOINT;
    assert!(
        endpoint.starts_with("https://"),
        "a plain-http feed would let anyone choose which package is offered: {endpoint}"
    );
    assert!(
        endpoint.ends_with("/cowork/updates/{{target}}-{{arch}}/latest.json"),
        "the per-platform path the feed serves (spec cowork-windows §Design 5): {endpoint}"
    );
}

#[test]
fn the_webview_gets_no_updater_plugin_permission() {
    // The host drives the updater; the webview only has the host's own three
    // commands. A `updater:default` grant here would let an injected script
    // reach the plugin API directly, choosing when the bundle gets replaced.
    for capability in ["capabilities/main.json", "capabilities/approval.json"] {
        let permissions: Vec<String> = read_json(capability)["permissions"]
            .as_array()
            .expect("capability must list permissions")
            .iter()
            .filter_map(|p| p.as_str().map(|s| s.to_string()))
            .collect();
        assert!(
            !permissions.iter().any(|p| p.starts_with("updater:")),
            "{capability} grants the updater plugin directly: {permissions:?}"
        );
    }
}

#[test]
fn every_configured_icon_exists_on_disk() {
    // `tauri build` fails late and confusingly when an icon path is wrong, and
    // the icons are generated (never hand-edited) so a stale path is easy to
    // leave behind.
    let icons = read_json("tauri.conf.json")["bundle"]["icon"]
        .as_array()
        .expect("bundle.icon must be listed")
        .iter()
        .map(|i| i.as_str().expect("icon paths are strings").to_string())
        .collect::<Vec<_>>();
    assert!(
        icons.iter().any(|i| i.ends_with(".icns")),
        "macOS needs .icns"
    );
    for icon in &icons {
        let path = manifest_dir().join(icon);
        assert!(path.is_file(), "missing icon {}", path.display());
    }
    // And the artwork they are generated FROM is tracked, so the set can be
    // regenerated (`npx tauri icon icons/source/rai.png`). It must be a REAL
    // PNG: the file B supplied was WebP named `.png`, which `tauri icon`
    // rejects with "Invalid PNG signature".
    let source = std::fs::read(manifest_dir().join("icons/source/rai.png"))
        .expect("missing icon source icons/source/rai.png");
    assert_eq!(
        &source[..8],
        b"\x89PNG\r\n\x1a\n",
        "icon source must be a real PNG"
    );
    let width = u32::from_be_bytes(source[16..20].try_into().unwrap());
    let height = u32::from_be_bytes(source[20..24].try_into().unwrap());
    assert_eq!(width, height, "icon source must be square");
    assert!(
        width >= 1024,
        "icon source must be at least 1024px (got {width})"
    );
}

#[test]
fn no_decision_shortcut_exists_anywhere_in_the_ipc_surface() {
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
                "{} declares {forbidden}; the decision belongs to the host's \
                 native window, never to a command the chat view can call",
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

    // Scoped to the `generate_handler!` block, so a command merely MENTIONED in
    // a comment or a doc link does not count as registered. Matched on the
    // `::name,` tail rather than `ipc::name`, because commands legitimately live
    // in sibling modules (`ipc_device`, `ipc_teach`) now that the surface covers
    // the machine and teach-by-conversation.
    let lib = read_text("src/lib.rs");
    let start = lib
        .find("generate_handler![")
        .expect("lib.rs must register the surface via generate_handler!");
    let rest = &lib[start + "generate_handler![".len()..];
    let end = rest
        .find(']')
        .expect("unterminated generate_handler![…] in lib.rs");
    let handler: Vec<&str> = rest[..end]
        .split(',')
        .map(str::trim)
        .filter(|entry| !entry.is_empty())
        .collect();
    for command in &registered {
        assert!(
            handler
                .iter()
                .any(|entry| entry.ends_with(&format!("::{command}"))),
            "{command} is allowlisted but never passed to generate_handler!"
        );
    }
    // And nothing is registered that the allowlist does not cover — otherwise a
    // command would be reachable with no `allow-…` permission to review.
    for entry in &handler {
        let name = entry.rsplit("::").next().unwrap_or(entry);
        assert!(
            registered.iter().any(|c| c == name),
            "{entry} is registered but missing from build.rs / IPC_COMMANDS"
        );
    }
}

#[test]
fn the_webview_door_lists_exactly_what_the_host_registers() {
    // `apps/cowork/src/ipc.ts` is the webview's single door, and its
    // `IPC_COMMANDS` is the other half of this allowlist. A command the bundle
    // calls but the host never registered fails at run time only, on the
    // desktop build — which no unit lane exercises. So it is compared here.
    let webview = read_text("../src/ipc.ts");
    let start = webview
        .find("export const IPC_COMMANDS = [")
        .expect("the webview must declare its command list");
    let open = webview[start..].find('[').expect("list opens") + start;
    let close = webview[open..].find(']').expect("list closes") + open;
    let declared: Vec<String> = webview[open + 1..close]
        .split(',')
        .map(|part| part.trim().trim_matches('"').trim().to_string())
        .filter(|part| !part.is_empty())
        .collect();

    assert_eq!(
        declared,
        cowork::IPC_COMMANDS
            .iter()
            .map(|c| c.to_string())
            .collect::<Vec<_>>(),
        "the webview's door and the host's surface drifted"
    );
    for forbidden in cowork::FORBIDDEN_IPC_COMMANDS {
        assert!(
            !declared.iter().any(|c| c == forbidden),
            "{forbidden} must not be reachable from the webview bundle"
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

#[test]
fn no_webview_can_emit_an_event_to_another_window() {
    // Review Pass 2 (B-P0-5): the decision window shows the row the HOST emitted.
    // A window that may emit (core:default ⊃ core:event:default ⊃ allow-emit /
    // allow-emit-to) could forge that row with a real pending id and fake fields,
    // and the person would confirm content they never saw. RED when either
    // capability grants core:default, core:event:default or an emit permission.
    for capability in ["capabilities/main.json", "capabilities/approval.json"] {
        let permissions: Vec<String> = read_json(capability)["permissions"]
            .as_array()
            .expect("capability must list permissions")
            .iter()
            .filter_map(|p| p.as_str().map(str::to_string))
            .collect();
        for banned in [
            "core:default",
            "core:event:default",
            "core:event:allow-emit",
            "core:event:allow-emit-to",
        ] {
            assert!(
                !permissions.iter().any(|p| p == banned),
                "{capability} grants {banned}"
            );
        }
    }
}
