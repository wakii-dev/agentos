//! Build script for the RAI Cowork host.
//!
//! Two compile-time facts are decided here.
//!
//! **1. The IPC surface.** `AppManifest::commands` is what makes the IPC surface
//! a *compile-time* fact: a command that is not in this list has no `allow-…`
//! permission to grant, so no capability can reach it (ADR-0059 §5, verified
//! against tauri-build 2.7.3 `src/acl.rs::AppManifest::commands`). The webview
//! therefore cannot gain a decision command by accident — B-P0-5 is closed by
//! the build, not by a runtime check that someone can forget.
//!
//! Keep this list in sync with `cowork::ipc::IPC_COMMANDS`; `tests/ipc_surface.rs`
//! fails when they drift. Which window may call which of them is decided by
//! `capabilities/{main,approval}.json`, asserted by the same test.
//!
//! **2. The release channel** (spec cowork-windows R-4, ADR-0083). The channel is
//! the client's trust anchor — which core, which realm, which update feed and
//! which signing key it believes — so it is baked in here from
//! `apps/cowork/release-channels/<channel>.json` and validated before a single
//! line of the crate compiles. A release build without `COWORK_RELEASE_CHANNEL`,
//! or a channel that still carries a placeholder, does not build at all. The
//! values reach the crate as `$OUT_DIR/release_channel_gen.rs`, which
//! `src/release_channel.rs` includes; only the `local` channel turns on
//! `cfg(cowork_sandbox)` — the TLS/DNS exceptions and the env overrides exist in
//! no other binary.
use std::net::SocketAddrV4;
use std::path::PathBuf;

use base64::Engine as _;
use serde_json::{Map, Value};

#[path = "build_extension.rs"]
mod build_extension;

const CHANNELS: &[&str] = &["local", "ci", "uat", "prod"];
const CHANNEL_ENV: &str = "COWORK_RELEASE_CHANNEL";
/// The same channel under a name `tauri ios|android build` forwards to the
/// Xcode/Gradle "build Rust code" step: tauri-cli 2.12.3 (`src/mobile/mod.rs`,
/// `env_vars`) passes on only `TAURI*`, `WRY*`, `CARGO_*`, `RUST_*`, `TMPDIR` and
/// `PATH`, so `COWORK_RELEASE_CHANNEL` never reaches this script on mobile. Both
/// set and different ⇒ the build stops (no silent pick).
const MOBILE_CHANNEL_ENV: &str = "TAURI_COWORK_RELEASE_CHANNEL";
const INGRESS_ENV: &str = "COWORK_SANDBOX_INGRESS";
const FEED_SUFFIX: &str = "/cowork/updates/{{target}}-{{arch}}/latest.json";
const KEYS: &[&str] = &[
    "name",
    "core_base_url",
    "oidc_issuer",
    "updater_endpoint",
    "updater_pubkey",
    "updater_pending",
    "extension_ids",
    "browser_order",
    "sandbox",
    "product_name", // optional app name of the channel's builds; checked by scripts/cowork-product-name.sh
];

fn main() {
    release_channel();
    let attributes =
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(&[
            "device_status",
            "device_link",
            "device_unlink",
            "device_jobs_waiting",
            "device_job_retry",
            "device_job_continue",
            "device_queue",
            "record_start",
            "record_stop",
            "record_save",
            "record_request_take",
            "portal_open",
            "extension_setup",
            "teach_pick_files",
            "teach_start",
            "teach_attach",
            "teach_attach_sample",
            "chat_attach",
            "teach_delete_sample",
            "teach_send",
            "teach_undo",
            "teach_workers",
            "teach_activate",
            "teach_propose",
            "teach_trial",
            "artifact_download_url",
            "run_pick_upload",
            "sample_download",
            "teach_sessions_mine",
            "teach_session_get",
            "teach_events_subscribe",
            "teach_open_take",
            "teach_step_recordings",
            "recording_steps_get",
            "test_replay_start",
            "test_replay_get",
            "run_summary_get",
            "profile_delete",
            "cowork_conversations_list",
            "cowork_conversation_get",
            "cowork_conversation_rename",
            "cowork_conversation_hide",
            "cowork_my_work_list",
            "auth_providers",
            "auth_login",
            "auth_status",
            "auth_sign_out",
            "chat_send",
            "runs_subscribe",
            "approvals_list",
            "approvals_review",
            "approvals_decide_native",
            "write_confirms_list",
            "write_confirm_review",
            "write_confirm_decide_native",
            "site_grant_review",
            "site_grant_decide_native",
            "site_grants_list",
            "site_grant_revoke",
            "update_status",
            "update_install",
            "update_relaunch",
        ]));
    tauri_build::try_build(attributes).expect("tauri-build failed: see tauri.conf.json");
}

/// Resolves, validates and generates the release channel. Panics with a named
/// reason on anything that is not a complete, real channel.
fn release_channel() {
    println!("cargo::rustc-check-cfg=cfg(cowork_sandbox)");
    println!("cargo:rerun-if-changed=../release-channels");
    println!("cargo:rerun-if-env-changed={CHANNEL_ENV}");
    println!("cargo:rerun-if-env-changed={MOBILE_CHANNEL_ENV}");
    println!("cargo:rerun-if-env-changed={INGRESS_ENV}");

    let profile = std::env::var("PROFILE").unwrap_or_default();
    let read = |key: &str| {
        std::env::var(key)
            .ok()
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty())
    };
    let requested = match (read(CHANNEL_ENV), read(MOBILE_CHANNEL_ENV)) {
        (Some(a), Some(b)) if a != b => {
            panic!("release_channel_conflict: {CHANNEL_ENV}={a} but {MOBILE_CHANNEL_ENV}={b}")
        }
        (Some(a), _) => Some(a),
        (None, b) => b,
    };
    let name = match requested {
        Some(value) => value,
        // A debug build is a developer on the kind sandbox; a release build is
        // something a user installs, so it must say where it belongs.
        _ if profile == "release" => panic!(
            "release_channel_missing: a release build needs {CHANNEL_ENV} (or {MOBILE_CHANNEL_ENV} on mobile)=<{}>",
            CHANNELS.join("|")
        ),
        _ => "local".to_string(),
    };
    if !CHANNELS.contains(&name.as_str()) {
        panic!("release_channel_unknown: {name} (expected one of {CHANNELS:?})");
    }

    let manifest_dir = PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").expect("cargo sets it"));
    let path = manifest_dir.join(format!("../release-channels/{name}.json"));
    println!("cargo:rerun-if-changed={}", path.display());
    let raw = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("release_channel_unreadable: {}: {e}", path.display()));
    let doc: Value = serde_json::from_str(&raw)
        .unwrap_or_else(|e| panic!("release_channel_invalid: {name}: not JSON: {e}"));
    let channel = Channel::validate(&name, &doc);
    check_extension_key(&manifest_dir, &channel);
    let generated = channel.render();

    let out = PathBuf::from(std::env::var("OUT_DIR").expect("cargo sets it"));
    std::fs::write(out.join("release_channel_gen.rs"), generated)
        .expect("write release_channel_gen.rs");
    build_extension::bundle(&manifest_dir, &out, &profile);
    if name == "local" {
        println!("cargo:rustc-cfg=cowork_sandbox");
    }
}

/// The extension ID Chrome derives from a manifest `key`: SHA-256 of the
/// base64-decoded DER public key, first 32 hex digits, `0-f` mapped to `a-p`.
fn extension_id_from_key(key: &str) -> Option<String> {
    use sha2::Digest as _;
    let der = base64::engine::general_purpose::STANDARD
        .decode(key.trim())
        .ok()
        .filter(|der| !der.is_empty())?;
    let digest = sha2::Sha256::digest(&der);
    Some(
        digest[..16]
            .iter()
            .flat_map(|byte| [byte >> 4, byte & 0x0f])
            .map(|nibble| char::from(b'a' + nibble))
            .collect(),
    )
}

/// R-3: the ID the extension gets when loaded unpacked (from `manifest.json`
/// `key`) must be one of this channel's `unpacked` extension IDs — otherwise
/// the native host's `allowed_origins` and the bridge pin name an extension
/// that does not exist and the bridge never connects.
fn check_extension_key(manifest_dir: &std::path::Path, channel: &Channel) {
    let path = manifest_dir.join("../../cowork-extension/manifest.json");
    println!("cargo:rerun-if-changed={}", path.display());
    let name = &channel.name;
    let raw = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("extension_manifest_unreadable: {}: {e}", path.display()));
    let doc: Value = serde_json::from_str(&raw)
        .unwrap_or_else(|e| panic!("extension_manifest_invalid: {}: {e}", path.display()));
    let key = doc
        .get("key")
        .and_then(Value::as_str)
        .unwrap_or_else(|| panic!("extension_key_missing: {} has no \"key\"", path.display()));
    let id = extension_id_from_key(key)
        .unwrap_or_else(|| panic!("extension_key_invalid: the manifest key is not base64 DER"));
    let listed = channel
        .extension_ids
        .iter()
        .any(|(listed, _, source)| *listed == id && *source == "IdSource::Unpacked");
    if !listed {
        panic!(
            "extension_id_mismatch: {name}: manifest.json key gives {id}, which is not an \
             unpacked extension_ids entry of release-channels/{name}.json"
        );
    }
}

struct Channel {
    name: String,
    core_base_url: String,
    oidc_issuer: String,
    updater_endpoint: String,
    updater_pubkey: Option<String>,
    /// `(id, browser, source)` as Rust expressions.
    extension_ids: Vec<(String, &'static str, &'static str)>,
    browser_order: Vec<&'static str>,
    /// `(hosts, ingress)` — only ever `Some` for `local`.
    sandbox: Option<(Vec<String>, String)>,
}

fn invalid(name: &str, reason: impl std::fmt::Display) -> ! {
    panic!("release_channel_invalid: {name}: {reason}")
}

fn string<'a>(name: &str, obj: &'a Map<String, Value>, key: &str) -> &'a str {
    obj.get(key)
        .and_then(Value::as_str)
        .unwrap_or_else(|| invalid(name, format!("{key} must be a string")))
}

/// Host-name-shaped names that only exist on a developer's machine (RFC 6761).
fn is_sandbox_name(host: &str) -> bool {
    host.ends_with(".test") || host.ends_with(".localhost")
}

/// Returns the host of an `https://` URL, refusing placeholders and anything
/// that is not a plain DNS name.
fn https_host(name: &str, field: &str, value: &str) -> String {
    let lower = value.to_ascii_lowercase();
    if ["<", ">", "placeholder", "example", "todo", "change-me"]
        .iter()
        .any(|marker| lower.contains(marker))
    {
        panic!(
            "release_channel_placeholder: {name}: {field} = {value} has no real host yet (OQ-9)"
        );
    }
    let rest = value
        .strip_prefix("https://")
        .unwrap_or_else(|| invalid(name, format!("{field} must be https: {value}")));
    let authority = rest.split('/').next().unwrap_or_default();
    let host = authority.split(':').next().unwrap_or_default();
    let shape_ok = !host.is_empty()
        && host
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'.' || b == b'-');
    if !shape_ok || value.chars().any(char::is_whitespace) {
        invalid(name, format!("{field} has no valid host: {value}"));
    }
    if name != "local" && is_sandbox_name(host) {
        invalid(
            name,
            format!("{field} names a sandbox-only host outside local: {host}"),
        );
    }
    host.to_string()
}

/// A Tauri updater public key is base64 of minisign's two-line public key text;
/// the key line is base64 of 42 bytes starting with the algorithm `Ed`.
fn check_pubkey(name: &str, key: &str) {
    let b64 = base64::engine::general_purpose::STANDARD;
    let text = b64
        .decode(key.trim())
        .ok()
        .and_then(|bytes| String::from_utf8(bytes).ok())
        .unwrap_or_else(|| invalid(name, "updater_pubkey is not base64 text"));
    let mut lines = text.lines();
    let comment_ok = lines
        .next()
        .is_some_and(|l| l.starts_with("untrusted comment:") && !l.contains("secret key"));
    let raw = lines.next().and_then(|l| b64.decode(l.trim()).ok());
    if !comment_ok || !raw.is_some_and(|k| k.len() == 42 && k.starts_with(b"Ed")) {
        invalid(name, "updater_pubkey is not a minisign public key");
    }
}

fn check_ingress(name: &str, value: &str) -> String {
    let addr: SocketAddrV4 = value.parse().unwrap_or_else(|_| {
        invalid(
            name,
            format!("sandbox ingress must be IPv4:port, got {value}"),
        )
    });
    if !(addr.ip().is_loopback() || addr.ip().is_private()) || addr.port() == 0 {
        invalid(
            name,
            format!("sandbox ingress must be a loopback/private IPv4:port, got {value}"),
        );
    }
    addr.to_string()
}

fn browser(name: &str, value: &Value, allow_any: bool) -> &'static str {
    match value.as_str() {
        Some("chrome") => "Some(Browser::Chrome)",
        Some("edge") => "Some(Browser::Edge)",
        Some("any") if allow_any => "None",
        other => invalid(name, format!("unknown browser {other:?}")),
    }
}

impl Channel {
    fn validate(name: &str, doc: &Value) -> Self {
        let obj = doc
            .as_object()
            .unwrap_or_else(|| invalid(name, "top level must be an object"));
        if let Some(extra) = obj.keys().find(|k| !KEYS.contains(&k.as_str())) {
            invalid(name, format!("unknown key {extra}"));
        }
        if string(name, obj, "name") != name {
            invalid(name, "the name field must match the file name");
        }
        let core_base_url = string(name, obj, "core_base_url").to_string();
        let oidc_issuer = string(name, obj, "oidc_issuer").to_string();
        let updater_endpoint = string(name, obj, "updater_endpoint").to_string();
        let mut hosts = vec![
            https_host(name, "core_base_url", &core_base_url),
            https_host(name, "oidc_issuer", &oidc_issuer),
        ];
        hosts.push(https_host(name, "updater_endpoint", &updater_endpoint));
        if !updater_endpoint.ends_with(FEED_SUFFIX)
            || updater_endpoint.trim_end_matches(FEED_SUFFIX).contains('{')
        {
            invalid(
                name,
                format!("updater_endpoint must end with {FEED_SUFFIX}"),
            );
        }

        let updater_pubkey = match obj.get("updater_pubkey") {
            Some(Value::String(key)) => {
                check_pubkey(name, key);
                Some(key.trim().to_string())
            }
            // AD-1: a channel may ship before its key exists only when it says so.
            Some(Value::Null) if obj.get("updater_pending").and_then(Value::as_str).is_some() => {
                None
            }
            _ => invalid(
                name,
                "updater_pubkey must be a key, or null with updater_pending",
            ),
        };

        let extension_ids: Vec<_> = obj
            .get("extension_ids")
            .and_then(Value::as_array)
            .filter(|list| !list.is_empty())
            .unwrap_or_else(|| invalid(name, "extension_ids must be a non-empty array"))
            .iter()
            .map(|entry| {
                let id = entry.get("id").and_then(Value::as_str).unwrap_or_default();
                if id.len() != 32 || !id.bytes().all(|b| (b'a'..=b'p').contains(&b)) {
                    invalid(name, format!("extension id is not 32 chars a-p: {id:?}"));
                }
                let browser = browser(name, entry.get("browser").unwrap_or(&Value::Null), true);
                let source = match entry.get("source").and_then(Value::as_str) {
                    Some("store") => "IdSource::Store",
                    Some("unpacked") => "IdSource::Unpacked",
                    other => invalid(name, format!("unknown extension source {other:?}")),
                };
                (id.to_string(), browser, source)
            })
            .collect();

        let browser_order: Vec<_> = obj
            .get("browser_order")
            .and_then(Value::as_array)
            .filter(|list| !list.is_empty())
            .unwrap_or_else(|| invalid(name, "browser_order must be a non-empty array"))
            .iter()
            .map(|b| {
                browser(name, b, false)
                    .trim_start_matches("Some(")
                    .trim_end_matches(')')
            })
            .collect();
        if (1..browser_order.len()).any(|i| browser_order[..i].contains(&browser_order[i])) {
            invalid(name, "browser_order lists a browser twice");
        }

        let sandbox = match (name, obj.get("sandbox")) {
            (_, None) => None,
            ("local", Some(sandbox)) => {
                let sandbox_hosts: Vec<String> = sandbox
                    .get("hosts")
                    .and_then(Value::as_array)
                    .unwrap_or_else(|| invalid(name, "sandbox.hosts must be an array"))
                    .iter()
                    .map(|h| h.as_str().unwrap_or_default().to_string())
                    .collect();
                if let Some(bad) = sandbox_hosts.iter().find(|h| !is_sandbox_name(h)) {
                    invalid(
                        name,
                        format!("sandbox host must end .test/.localhost: {bad:?}"),
                    );
                }
                let ingress = match std::env::var(INGRESS_ENV) {
                    Ok(value) if !value.trim().is_empty() => value.trim().to_string(),
                    _ => string(name, sandbox.as_object().unwrap(), "ingress").to_string(),
                };
                Some((sandbox_hosts, check_ingress(name, &ingress)))
            }
            (_, Some(_)) => invalid(name, "sandbox is only allowed in the local channel"),
        };
        if name != "local" && std::env::var(INGRESS_ENV).is_ok_and(|v| !v.trim().is_empty()) {
            invalid(
                name,
                format!("{INGRESS_ENV} is only accepted for the local channel"),
            );
        }
        if let Some((sandbox_hosts, _)) = &sandbox
            && let Some(host) = hosts.iter().find(|h| !sandbox_hosts.contains(h))
        {
            invalid(name, format!("{host} is not one of the sandbox hosts"));
        }

        Self {
            name: name.to_string(),
            core_base_url,
            oidc_issuer,
            updater_endpoint,
            updater_pubkey,
            extension_ids,
            browser_order,
            sandbox,
        }
    }

    fn render(&self) -> String {
        let mut out = String::from("// @generated by build.rs from release-channels/*.json\n");
        out += &format!("pub const NAME: &str = {:?};\n", self.name);
        out += &format!(
            "pub const CORE_BASE_URL: &str = {:?};\n",
            self.core_base_url
        );
        out += &format!("pub const OIDC_ISSUER: &str = {:?};\n", self.oidc_issuer);
        out += &format!(
            "pub const UPDATER_ENDPOINT: &str = {:?};\n",
            self.updater_endpoint
        );
        out += &format!(
            "pub const UPDATER_PUBKEY: Option<&str> = {:?};\n",
            self.updater_pubkey
        );
        out += "pub const EXTENSION_IDS: &[ExtensionId] = &[\n";
        for (id, browser, source) in &self.extension_ids {
            out += &format!(
                "    ExtensionId {{ id: {id:?}, browser: {browser}, source: {source} }},\n"
            );
        }
        out += "];\n";
        let order: Vec<_> = self.browser_order.iter().map(|b| b.to_string()).collect();
        out += &format!(
            "pub const BROWSER_ORDER: &[Browser] = &[{}];\n",
            order.join(", ")
        );
        if let Some((hosts, ingress)) = &self.sandbox {
            out += &format!("pub const SANDBOX_HOSTS: &[&str] = &{hosts:?};\n");
            out += &format!("pub const SANDBOX_INGRESS: &str = {ingress:?};\n");
        }
        out
    }
}
