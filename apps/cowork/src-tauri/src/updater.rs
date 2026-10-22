//! Continuous update: check when the app opens, then every
//! [`CHECK_INTERVAL`]; download, install, and then ASK before restarting.
//!
//! Why the host drives this and not the webview: `tauri-plugin-updater` verifies
//! every package against the minisign/Ed25519 public key of this build's release
//! channel (ADR-0059 §1 — "updater ký minisign, không tắt được"; ADR-0083: one
//! key per channel, so a package signed for another channel is refused), and
//! the decision of *when* to replace the application on disk belongs to the
//! process that owns the bundle, not to the view that renders knowledge-base
//! text (B-P0-5). The webview gets three narrow commands and an event; it cannot
//! choose an endpoint, a version, or a package.
//!
//! **One network policy, not two.** The update check talks to the same kind
//! core as every other call — on the sandbox build, an ingress with a
//! self-signed certificate that is absent from DNS. Rather than give
//! the updater its own `reqwest` configuration, [`check`] routes the plugin's
//! client through [`crate::http::apply_host_policy`] — the single function that
//! holds both sandbox exceptions and compiles them into the `local` channel
//! only. A ci/uat/prod feed therefore gets a fully verified chain, always.
//!
//! What makes that safe even on the sandbox: the feed JSON is **not** trusted.
//! Tampering with it can at most point the updater at a different URL; the bytes
//! that come back still have to carry a signature made with the private key that
//! never leaves the release machine, or [`Update::download_and_install`] refuses
//! them. Integrity rests on the signature, not on the transport.

use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_updater::UpdaterExt as _;

use crate::MAIN_WINDOW;
use crate::release_channel;

/// How often the app looks for a new build while it is running (B: "kiểm khi mở
/// app + mỗi 15 phút").
pub const CHECK_INTERVAL: Duration = Duration::from_secs(15 * 60);

/// Bound on the check and the download, so a hung feed cannot wedge the loop.
const REQUEST_TIMEOUT: Duration = Duration::from_secs(60);

/// Event the host emits whenever [`UpdateStatus`] changes.
pub const UPDATE_EVENT: &str = "cowork://update";

/// Stages the webview renders. Strings, not an enum over the IPC boundary, so
/// adding one later cannot break an older webview build mid-update.
pub const STAGE_IDLE: &str = "idle";
pub const STAGE_CHECKING: &str = "checking";
pub const STAGE_AVAILABLE: &str = "available";
pub const STAGE_INSTALLING: &str = "installing";
pub const STAGE_READY: &str = "ready";
pub const STAGE_ERROR: &str = "error";

/// Failures of the update path. Short, stable `code:detail` strings — never a
/// response body, which a hostile feed controls.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum UpdateError {
    /// This build's release channel has no updater key yet (AD-1: `ci` until
    /// D-3). Reported like any other failure — never a silent no-op.
    #[error("updater_not_configured")]
    NotConfigured,
    /// The feed could not be read, or it was not a valid manifest.
    #[error("updater_check_failed:{0}")]
    Check(String),
    /// The package failed to download, failed signature verification, or could
    /// not replace the installed bundle.
    #[error("updater_install_failed:{0}")]
    Install(String),
    /// `update_install` was called with nothing pending.
    #[error("updater_nothing_pending")]
    NothingPending,
}

impl serde::Serialize for UpdateError {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_string())
    }
}

impl UpdateError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::NotConfigured => "updater_not_configured",
            Self::Check(_) => "updater_check_failed",
            Self::Install(_) => "updater_install_failed",
            Self::NothingPending => "updater_nothing_pending",
        }
    }
}

/// Short, body-free description of a plugin error.
///
/// Uses `Display` truncated rather than matching the plugin's variants: the
/// payloads carry URLs and IO detail, and matching every variant would couple
/// this module to the plugin's internals for no gain. 160 characters is enough
/// to tell "signature rejected" from "connection refused" in a support bundle.
fn describe(err: &tauri_plugin_updater::Error) -> String {
    err.to_string().chars().take(160).collect()
}

/// What the webview may know about updates. Carries no URL and no signature —
/// nothing the view could act on independently.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct UpdateStatus {
    /// One of the `STAGE_*` constants.
    pub stage: String,
    /// Version this process is running.
    pub current_version: String,
    /// Version offered by the feed, once one is known.
    pub available_version: Option<String>,
    /// Release notes from the manifest, trimmed. Rendered as TEXT by the
    /// webview, never as markup — it comes from the feed.
    pub notes: Option<String>,
    /// `code:detail` of the last failure, for the support line.
    pub detail: Option<String>,
    /// `true` once at least one check completed, so the UI can tell "no update"
    /// from "not looked yet".
    pub checked: bool,
}

/// Longest release note the host forwards. A feed is remote input; an unbounded
/// string would be a free channel into the UI.
const MAX_NOTES_LEN: usize = 2000;

impl UpdateStatus {
    pub fn idle(current_version: impl Into<String>) -> Self {
        Self {
            stage: STAGE_IDLE.to_string(),
            current_version: current_version.into(),
            available_version: None,
            notes: None,
            detail: None,
            checked: false,
        }
    }
}

/// Clamps and tidies a release note from the feed.
pub fn sanitize_notes(raw: Option<&str>) -> Option<String> {
    let trimmed = raw?.trim();
    if trimmed.is_empty() {
        return None;
    }
    // Control bytes (including CR) are dropped: the note ends up in a DOM text
    // node and in the host log line, and a lone CR mangles the latter.
    let cleaned: String = trimmed
        .chars()
        .filter(|c| *c == '\n' || !c.is_control())
        .take(MAX_NOTES_LEN)
        .collect();
    (!cleaned.is_empty()).then_some(cleaned)
}

/// Process-wide update state: the status the webview reads, plus the manifest of
/// the pending release.
///
/// The pending release is kept as the manifest JSON rather than as an `Update`
/// handle, because [`tauri_plugin_updater::Updater::restore_update`] rebuilds the
/// handle from exactly this value — so installing needs no second round trip to
/// the feed, and nothing non-trivial has to be stored across tasks.
pub struct UpdateState {
    status: Mutex<UpdateStatus>,
    pending: Mutex<Option<serde_json::Value>>,
}

impl UpdateState {
    pub fn new(current_version: impl Into<String>) -> Self {
        Self {
            status: Mutex::new(UpdateStatus::idle(current_version)),
            pending: Mutex::new(None),
        }
    }

    pub fn status(&self) -> UpdateStatus {
        self.status.lock().expect("update status poisoned").clone()
    }

    fn set_stage(&self, stage: &str, detail: Option<String>) -> UpdateStatus {
        let mut status = self.status.lock().expect("update status poisoned");
        status.stage = stage.to_string();
        status.detail = detail;
        status.clone()
    }

    fn set_available(&self, version: String, notes: Option<String>) -> UpdateStatus {
        let mut status = self.status.lock().expect("update status poisoned");
        status.stage = STAGE_AVAILABLE.to_string();
        status.available_version = Some(version);
        status.notes = notes;
        status.detail = None;
        status.checked = true;
        status.clone()
    }

    fn set_up_to_date(&self) -> UpdateStatus {
        let mut status = self.status.lock().expect("update status poisoned");
        status.stage = STAGE_IDLE.to_string();
        status.available_version = None;
        status.notes = None;
        status.detail = None;
        status.checked = true;
        status.clone()
    }

    fn remember(&self, manifest: Option<serde_json::Value>) {
        *self.pending.lock().expect("pending update poisoned") = manifest;
    }

    fn take_pending(&self) -> Option<serde_json::Value> {
        self.pending
            .lock()
            .expect("pending update poisoned")
            .clone()
    }
}

/// One line per update event: stage, versions, outcome. A desktop host has no
/// `/metrics` endpoint to scrape, so observability is a line support can grep
/// (rules §6.7) — the same shape `http::observe` uses.
fn observe(stage: &str, status: &UpdateStatus) {
    eprintln!(
        "agentos_cowork_update stage={stage} current={} available={} detail={}",
        status.current_version,
        status.available_version.as_deref().unwrap_or("-"),
        status.detail.as_deref().unwrap_or("-")
    );
}

/// Publishes the status to the main window and the log.
fn publish(app: &tauri::AppHandle, stage: &str, status: UpdateStatus) {
    observe(stage, &status);
    // An emit failure means the window is gone; the log line above is the record.
    let _ = app.emit_to(MAIN_WINDOW, UPDATE_EVENT, status);
}

/// The release channel's feed and key, or [`UpdateError::NotConfigured`].
///
/// Both come from [`crate::release_channel`], never from `tauri.conf.json`: the
/// feed and the key a build trusts are part of its channel (R-4), so a binary
/// cannot be re-pointed or re-keyed without a new signed build.
pub fn channel_feed() -> Result<(url::Url, &'static str), UpdateError> {
    let pubkey = release_channel::UPDATER_PUBKEY.ok_or(UpdateError::NotConfigured)?;
    let endpoint = url::Url::parse(release_channel::UPDATER_ENDPOINT)
        .map_err(|e| UpdateError::Check(format!("endpoint:{e}")))?;
    Ok((endpoint, pubkey))
}

/// Builds the plugin's updater for this channel, with the host's network policy.
fn updater(app: &tauri::AppHandle) -> Result<tauri_plugin_updater::Updater, UpdateError> {
    let (endpoint, pubkey) = channel_feed()?;
    let host = endpoint.host_str().unwrap_or_default().to_string();
    app.updater_builder()
        .endpoints(vec![endpoint])
        .map_err(|e| UpdateError::Check(describe(&e)))?
        .pubkey(pubkey)
        .timeout(REQUEST_TIMEOUT)
        .configure_client(move |builder| crate::http::apply_host_policy(builder, &host))
        .build()
        .map_err(|e| UpdateError::Check(describe(&e)))
}

/// Checks the feed once and records the outcome.
///
/// Returns the offered version, or `None` when this build is current.
pub async fn check(app: &tauri::AppHandle) -> Result<Option<String>, UpdateError> {
    let state = app.state::<UpdateState>();
    publish(app, STAGE_CHECKING, state.set_stage(STAGE_CHECKING, None));

    let updater = updater(app)?;
    let found = updater
        .check()
        .await
        .map_err(|e| UpdateError::Check(describe(&e)))?;

    match found {
        Some(update) => {
            let version = update.version.clone();
            let notes = sanitize_notes(update.body.as_deref());
            state.remember(Some(update.raw_json.clone()));
            let status = state.set_available(version.clone(), notes);
            publish(app, STAGE_AVAILABLE, status);
            Ok(Some(version))
        }
        None => {
            state.remember(None);
            let status = state.set_up_to_date();
            publish(app, STAGE_IDLE, status);
            Ok(None)
        }
    }
}

/// Downloads and installs the pending release, leaving the app running.
///
/// Stops short of restarting on purpose: B asked to be *asked*. The restart is a
/// separate command the user triggers ([`crate::ipc::update_relaunch`]), so an
/// update never interrupts work in progress.
pub async fn install(app: &tauri::AppHandle) -> Result<String, UpdateError> {
    let manifest = {
        let state = app.state::<UpdateState>();
        state.take_pending().ok_or(UpdateError::NothingPending)?
    };
    let updater = updater(app)?;
    // restore_update rebuilds the release from the manifest we already verified
    // the shape of — no second request, so the version installed is exactly the
    // version the user was shown.
    let update = updater
        .restore_update(manifest)
        .map_err(|e| UpdateError::Install(describe(&e)))?
        .ok_or(UpdateError::NothingPending)?;

    let version = update.version.clone();
    {
        let state = app.state::<UpdateState>();
        publish(
            app,
            STAGE_INSTALLING,
            state.set_stage(STAGE_INSTALLING, None),
        );
    }

    // download_and_install verifies the minisign signature against the
    // channel's public key before it touches the installed bundle; an unsigned or
    // tampered package fails here.
    let outcome = update
        .download_and_install(|_chunk, _total| {}, || {})
        .await;

    let state = app.state::<UpdateState>();
    match outcome {
        Ok(()) => {
            state.remember(None);
            let status = state.set_stage(STAGE_READY, None);
            publish(app, STAGE_READY, status);
            Ok(version)
        }
        Err(err) => {
            let failure = UpdateError::Install(describe(&err));
            let status = state.set_stage(STAGE_ERROR, Some(failure.to_string()));
            publish(app, STAGE_ERROR, status);
            Err(failure)
        }
    }
}

/// Runs a check now and then every [`CHECK_INTERVAL`], for the life of the app.
///
/// Failures are recorded and the loop continues: a feed that is down (the local
/// cluster is often not running) must not stop the app from retrying later, and
/// must not be silent either — every attempt leaves a log line and an event.
pub fn spawn_watcher(app: tauri::AppHandle) {
    tauri::async_runtime::spawn(async move {
        loop {
            if let Err(err) = check(&app).await {
                let state = app.state::<UpdateState>();
                let status = state.set_stage(STAGE_ERROR, Some(err.to_string()));
                publish(&app, STAGE_ERROR, status);
            }
            tokio::time::sleep(CHECK_INTERVAL).await;
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_check_interval_is_the_agreed_fifteen_minutes() {
        assert_eq!(CHECK_INTERVAL, Duration::from_secs(900));
    }

    #[test]
    fn the_feed_and_key_are_the_release_channel_s() {
        match channel_feed() {
            Ok((endpoint, pubkey)) => {
                assert_eq!(endpoint.scheme(), "https");
                assert_eq!(Some(pubkey), release_channel::UPDATER_PUBKEY);
                // The per-platform path survives parsing; the plugin substitutes
                // both the raw and the percent-encoded spelling of the variables.
                assert!(
                    endpoint.path().ends_with("latest.json")
                        && endpoint.path().contains("7Btarget"),
                    "{endpoint}"
                );
            }
            // AD-1: a channel without a key yet fails with the NAMED error.
            Err(err) => {
                assert_eq!(release_channel::UPDATER_PUBKEY, None);
                assert_eq!(err.code(), "updater_not_configured");
            }
        }
    }

    #[test]
    fn the_feed_host_decides_the_network_policy() {
        // The join between the updater and the single network policy: the
        // sandbox feed gets the exception only in a sandbox build, a real feed
        // never does.
        let host = url::Url::parse(release_channel::UPDATER_ENDPOINT)
            .unwrap()
            .host_str()
            .unwrap()
            .to_string();
        assert_eq!(
            crate::http::accepts_self_signed(&host),
            cfg!(cowork_sandbox),
            "{host}"
        );
        assert!(!crate::http::accepts_self_signed("releases.fptshop.com.vn"));
        assert!(!crate::http::accepts_self_signed(""));
    }

    /// minisign-verify's own published `test` vector (a throwaway, test-only key
    /// pair from that crate's test suite — NOT any channel key): a signature of
    /// the bytes `test`.
    const OTHER_KEY_PUBLIC: &str = "untrusted comment: minisign public key E7620F1842B4E81F\nRWQf6LRCGA9i53mlYecO4IzT51TGPpvWucNSCh1CBM0QTaLn73Y7GFO3";
    const OTHER_KEY_SIGNATURE: &str = "untrusted comment: signature from minisign secret key\nRUQf6LRCGA9i559r3g7V1qNyJDApGip8MfqcadIgT9CuhV3EMhHoN1mGTkUidF/z7SrlQgXdy8ofjb7bNJJylDOocrCo8KLzZwo=\ntrusted comment: timestamp:1633700835\tfile:test\tprehashed\nwLMDjy9FLAuxZ3q4NlEvkgtyhrr0gtTu6KC4KBJdITbbOeAi1zBIYo0v4iTgt8jJpIidRJnp94ABQkJAgAooBQ==";

    /// The verification tauri-plugin-updater 2.14 performs (`verify_signature`:
    /// base64 → minisign text → `PublicKey::decode` → `verify`), with the same
    /// verifier crate, so the test pins the property, not a re-implementation.
    fn plugin_verify(pubkey_b64: &str, signature_text: &str, bytes: &[u8]) -> bool {
        use base64::Engine as _;
        let Ok(raw) = base64::engine::general_purpose::STANDARD.decode(pubkey_b64) else {
            return false;
        };
        let Ok(text) = String::from_utf8(raw) else {
            return false;
        };
        let (Ok(key), Ok(sig)) = (
            minisign_verify::PublicKey::decode(&text),
            minisign_verify::Signature::decode(signature_text),
        ) else {
            return false;
        };
        key.verify(bytes, &sig, true).is_ok()
    }

    #[test]
    fn a_package_signed_with_another_channel_s_key_is_rejected() {
        use base64::Engine as _;
        let other = base64::engine::general_purpose::STANDARD.encode(OTHER_KEY_PUBLIC);
        // Positive control: the signature IS valid under the key that made it,
        // so a rejection below is about the key, not a broken fixture.
        assert!(plugin_verify(&other, OTHER_KEY_SIGNATURE, b"test"));
        assert!(!plugin_verify(&other, OTHER_KEY_SIGNATURE, b"tampered"));
        // This build's channel key refuses it (R-5: "bản ký bằng khoá kênh A bị
        // app kênh B từ chối").
        if let Some(channel_key) = release_channel::UPDATER_PUBKEY {
            assert!(!plugin_verify(channel_key, OTHER_KEY_SIGNATURE, b"test"));
        }
    }

    #[test]
    fn status_starts_unchecked_so_the_ui_can_tell_it_apart_from_up_to_date() {
        let state = UpdateState::new("0.1.0");
        let status = state.status();
        assert_eq!(status.stage, STAGE_IDLE);
        assert_eq!(status.current_version, "0.1.0");
        assert_eq!(status.available_version, None);
        assert!(!status.checked, "nothing has been looked up yet");
    }

    #[test]
    fn status_transitions_record_version_notes_and_errors() {
        let state = UpdateState::new("0.1.0");
        let available = state.set_available("0.2.0".into(), Some("Sửa lỗi nghỉ phép".into()));
        assert_eq!(available.stage, STAGE_AVAILABLE);
        assert_eq!(available.available_version.as_deref(), Some("0.2.0"));
        assert_eq!(available.notes.as_deref(), Some("Sửa lỗi nghỉ phép"));
        assert!(available.checked);

        // A later successful check that finds nothing must CLEAR the offer,
        // otherwise the banner would advertise a version that was withdrawn.
        let current = state.set_up_to_date();
        assert_eq!(current.stage, STAGE_IDLE);
        assert_eq!(current.available_version, None);
        assert_eq!(current.notes, None);
        assert!(current.checked);

        let failed = state.set_stage(STAGE_ERROR, Some("updater_check_failed:connect".into()));
        assert_eq!(failed.stage, STAGE_ERROR);
        assert_eq!(
            failed.detail.as_deref(),
            Some("updater_check_failed:connect")
        );
    }

    #[test]
    fn pending_manifest_round_trips_and_is_dropped_once_installed() {
        let state = UpdateState::new("0.1.0");
        assert_eq!(state.take_pending(), None);
        state.remember(Some(serde_json::json!({ "version": "0.2.0" })));
        assert_eq!(
            state.take_pending(),
            Some(serde_json::json!({ "version": "0.2.0" }))
        );
        state.remember(None);
        assert_eq!(state.take_pending(), None);
        assert_eq!(
            UpdateError::NothingPending.code(),
            "updater_nothing_pending"
        );
    }

    #[test]
    fn release_notes_from_the_feed_are_bounded_and_control_free() {
        assert_eq!(sanitize_notes(None), None);
        assert_eq!(sanitize_notes(Some("   ")), None);
        assert_eq!(
            sanitize_notes(Some("  Sửa lỗi  ")).as_deref(),
            Some("Sửa lỗi")
        );
        // Newlines survive (they are meaningful in a changelog); other control
        // bytes do not, because the note also goes to a single log line.
        assert_eq!(
            sanitize_notes(Some("một\nhai\rba\u{0}")).as_deref(),
            Some("một\nhaiba")
        );
        // A feed is remote input: an unbounded note would be a free channel.
        let long = "x".repeat(MAX_NOTES_LEN * 3);
        assert_eq!(
            sanitize_notes(Some(&long)).unwrap().chars().count(),
            MAX_NOTES_LEN
        );
    }

    #[test]
    fn update_errors_serialize_as_stable_code_strings() {
        assert_eq!(
            serde_json::to_string(&UpdateError::Check("connect".into())).unwrap(),
            "\"updater_check_failed:connect\""
        );
        assert_eq!(
            serde_json::to_string(&UpdateError::Install("signature".into())).unwrap(),
            "\"updater_install_failed:signature\""
        );
        assert_eq!(
            serde_json::to_string(&UpdateError::NotConfigured).unwrap(),
            "\"updater_not_configured\""
        );
    }

    #[test]
    fn the_status_payload_carries_no_url_and_no_signature() {
        // The webview must not be able to act on the feed itself: it gets a
        // version and a note, never a download URL it could fetch.
        let state = UpdateState::new("0.1.0");
        state.set_available("0.2.0".into(), Some("note".into()));
        let json = serde_json::to_string(&state.status()).unwrap();
        for leaked in ["http", "url", "signature", "pubkey"] {
            assert!(!json.contains(leaked), "status leaked {leaked}: {json}");
        }
    }
}
