//! Staying current through App Center (spec cowork-appcenter-distribution R-7).
//!
//! App Center is the one source of "which build is newest" for every platform
//! (B 2026-12-05). This host does not read App Center itself — its API lives on
//! the company network, has no auth and holds the per-environment AppId — but
//! asks the core, which reads it (R-4, R-5):
//!
//! * `GET /cowork/releases/latest?platform=…&current_version=…[&current_code=…]`
//!   → `{version_id, version, version_code, release_notes, is_force, show_popup,
//!   update_available}` — checked when the app opens and every [`CHECK_INTERVAL`].
//! * `GET /cowork/releases/{version_id}/download-link?platform=…` → `{url}` —
//!   fetched only when the person presses "Cập nhật", never cached.
//!
//! **The webview never holds a link.** It gets a version, a note and a stage;
//! `update_install` makes the HOST fetch the link with its own bearer, re-check
//! it ([`download_link`]: https, or `itms-services` with an https manifest on iOS
//! only) and open it with the system opener — the same posture as
//! `ipc_links::portal_open` and `ipc_run::sample_download`. Nothing is installed
//! silently: the OS (Gatekeeper, SmartScreen, iOS Enterprise) checks the file's
//! signature when the person opens it.
//!
//! **Force (`is_force`) is a lock, not a hint.** Stage `required` makes the
//! webview cover the app with a layer that only offers "Cập nhật"; a later check
//! that fails, or a sign-out, never lifts it ([`UpdateState::apply`]).
//!
//! One network policy: the calls go through [`crate::http::CoreClient`] — the
//! host's single client, TLS posture and observability line.

use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_opener::OpenerExt as _;

use crate::ipc::IpcError;
use crate::{HostState, MAIN_WINDOW};

#[path = "app_update_wire.rs"]
mod wire;
pub use wire::*;

/// B: "kiểm khi mở app + mỗi 15 phút".
pub const CHECK_INTERVAL: Duration = Duration::from_secs(15 * 60);

/// How often the watcher wakes to see whether a check is due. Short so that a
/// person who signs in after opening the app is checked within a minute; the
/// wake itself reads in-process state only (no network).
pub const WATCH_TICK: Duration = Duration::from_secs(60);

/// Event the host emits whenever [`UpdateStatus`] changes.
pub const UPDATE_EVENT: &str = "cowork://update";

/// Stages the webview renders. Strings, not an enum over the IPC boundary, so
/// adding one later cannot break an older webview build.
pub const STAGE_IDLE: &str = "idle";
pub const STAGE_CHECKING: &str = "checking";
pub const STAGE_AVAILABLE: &str = "available";
pub const STAGE_REQUIRED: &str = "required";
pub const STAGE_ERROR: &str = "error";

/// Failures of the update path. Short, stable `code:detail` strings — never a
/// response body and never a link.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum UpdateError {
    /// This OS has no App Center platform (a Linux dev build).
    #[error("update_unsupported_platform")]
    UnsupportedPlatform,
    /// The core could not answer (`status_503:cowork_release_not_configured`,
    /// `status_503:cowork_release_source_failed`, `transport:…`).
    #[error("update_check_failed:{0}")]
    Check(String),
    /// The core answered 2xx with a body that breaks the contract.
    #[error("update_bad_response:{0}")]
    BadResponse(&'static str),
    /// `update_install` was called with no release on offer.
    #[error("update_nothing_pending")]
    NothingPending,
    /// The download link failed the host's own scheme/host check.
    #[error("update_link_rejected:{0}")]
    LinkRejected(&'static str),
    /// The system opener refused the link.
    #[error("update_open_failed:{0}")]
    Open(String),
}

impl Serialize for UpdateError {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_string())
    }
}

impl UpdateError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::UnsupportedPlatform => "update_unsupported_platform",
            Self::Check(_) => "update_check_failed",
            Self::BadResponse(_) => "update_bad_response",
            Self::NothingPending => "update_nothing_pending",
            Self::LinkRejected(_) => "update_link_rejected",
            Self::Open(_) => "update_open_failed",
        }
    }
}

/// What the webview may know about updates. Carries no link and no release id.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct UpdateStatus {
    /// One of the `STAGE_*` constants.
    pub stage: String,
    /// Version this process is running.
    pub current_version: String,
    /// Version on offer, once one is known.
    pub available_version: Option<String>,
    /// Release notes, trimmed and bounded. Rendered as TEXT by the webview.
    pub notes: Option<String>,
    /// `code:detail` of the last failure, for the support line.
    pub detail: Option<String>,
    /// `true` once at least one check reached the core.
    pub checked: bool,
}

/// Process-wide update state: the status the webview reads plus the offer the
/// host keeps (the release id never crosses IPC).
pub struct UpdateState {
    inner: Mutex<(UpdateStatus, Option<Offer>)>,
}

impl UpdateState {
    pub fn new(current_version: impl Into<String>) -> Self {
        let status = UpdateStatus {
            stage: STAGE_IDLE.to_string(),
            current_version: current_version.into(),
            available_version: None,
            notes: None,
            detail: None,
            checked: false,
        };
        Self {
            inner: Mutex::new((status, None)),
        }
    }

    pub fn status(&self) -> UpdateStatus {
        self.inner.lock().expect("update state poisoned").0.clone()
    }

    /// The release on offer, if any.
    pub fn offer(&self) -> Option<Offer> {
        self.inner.lock().expect("update state poisoned").1.clone()
    }

    /// Marks a check as started — only when nothing is on offer, so a banner or
    /// a force lock does not flicker away every 15 minutes. `None` = unchanged.
    pub fn begin_check(&self) -> Option<UpdateStatus> {
        let mut guard = self.inner.lock().expect("update state poisoned");
        if guard.1.is_some() {
            return None;
        }
        guard.0.stage = STAGE_CHECKING.to_string();
        Some(guard.0.clone())
    }

    /// Applies the outcome of one check and returns the new status.
    ///
    /// A failed check or a sign-out never withdraws a known offer or lifts a
    /// force lock — only the core saying "up to date" (or a newer offer) does.
    pub fn apply(&self, outcome: Outcome) -> UpdateStatus {
        let mut guard = self.inner.lock().expect("update state poisoned");
        let (status, offer) = &mut *guard;
        match outcome {
            Outcome::SignedOut => {
                status.detail = None;
                if offer.is_none() {
                    status.stage = STAGE_IDLE.to_string();
                }
            }
            Outcome::UpToDate => {
                *offer = None;
                status.stage = STAGE_IDLE.to_string();
                status.available_version = None;
                status.notes = None;
                status.detail = None;
                status.checked = true;
            }
            Outcome::Offer(found) => {
                status.stage = if found.force {
                    STAGE_REQUIRED
                } else {
                    STAGE_AVAILABLE
                }
                .to_string();
                status.available_version = Some(found.version.clone());
                status.notes = found.notes.clone();
                status.detail = None;
                status.checked = true;
                *offer = Some(found);
            }
            Outcome::Failed(err) => {
                status.detail = Some(err.to_string());
                if offer.is_none() {
                    status.stage = STAGE_ERROR.to_string();
                }
            }
        }
        status.clone()
    }
}

/// One line per update event — no link, no release id (R-5). A desktop host has
/// no `/metrics` endpoint, so this is the line support greps (`http::observe`).
fn observe(event: &str, status: &UpdateStatus) {
    eprintln!(
        "agentos_cowork_update event={event} stage={} current={} available={} code={} detail={}",
        status.stage,
        status.current_version,
        status.available_version.as_deref().unwrap_or("-"),
        build_code().map_or_else(|| "-".to_string(), |c| c.to_string()),
        status.detail.as_deref().unwrap_or("-")
    );
}

/// Publishes the status to the main window and the log.
fn publish(app: &tauri::AppHandle, event: &str, status: UpdateStatus) {
    observe(event, &status);
    // An emit failure means the window is gone; the log line is the record.
    let _ = app.emit_to(MAIN_WINDOW, UPDATE_EVENT, status);
}

/// Asks the core for the latest release of this platform.
async fn fetch_latest(host: &HostState, platform: &str) -> Outcome {
    let bearer = match host.bearer().await {
        Ok(bearer) => bearer,
        Err(err) => return classify(&err),
    };
    let query = latest_query(platform, env!("CARGO_PKG_VERSION"), build_code());
    let request = match host
        .core()
        .request(reqwest::Method::GET, &LATEST_SEGMENTS, &bearer, &[])
    {
        Ok(request) => request.query(&query),
        Err(err) => return Outcome::Failed(check_failed(&err)),
    };
    match host.core().json("cowork.releases.latest", request).await {
        Ok(body) => parse_latest(&body, platform),
        Err(err) => classify(&IpcError::Http(err)),
    }
}

/// Runs one check and publishes the result. Returns the outcome for the watcher.
pub async fn check(app: &tauri::AppHandle) -> Outcome {
    let Some(platform) = platform() else {
        return Outcome::Failed(UpdateError::UnsupportedPlatform);
    };
    let state = app.state::<UpdateState>();
    if let Some(status) = state.begin_check() {
        publish(app, "check", status);
    }
    let outcome = fetch_latest(&app.state::<HostState>(), platform).await;
    let signed_out = outcome == Outcome::SignedOut;
    let status = state.apply(outcome.clone());
    publish(
        app,
        if signed_out { "signed_out" } else { "checked" },
        status,
    );
    outcome
}

/// "Cập nhật": fetch the link of the release on offer and open it in the system
/// browser / OS. Returns the version opened. Leaves the stage as it is — the
/// person installs it themselves; a force lock stays until the new build runs.
pub async fn install(app: &tauri::AppHandle) -> Result<String, IpcError> {
    let platform = platform().ok_or(UpdateError::UnsupportedPlatform)?;
    let offer = app
        .state::<UpdateState>()
        .offer()
        .ok_or(UpdateError::NothingPending)?;
    let host = app.state::<HostState>();
    let bearer = host.bearer().await?;
    let request = host
        .core()
        .request(
            reqwest::Method::GET,
            &link_segments(&offer.version_id),
            &bearer,
            &[],
        )?
        .query(&[("platform", platform)]);
    let body = match host
        .core()
        .json("cowork.releases.download_link", request)
        .await
    {
        Ok(body) => body,
        Err(err) => {
            if offer_is_stale(&err) {
                // A newer build replaced the one on offer: refresh it now so the
                // banner (or the force lock) names it and the next press opens it.
                let app = app.clone();
                tauri::async_runtime::spawn(async move {
                    check(&app).await;
                });
            }
            return Err(err.into());
        }
    };
    let url = download_link(&body, platform == "ios")?;
    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|e| UpdateError::Open(short(&e.to_string())))?;
    publish(app, "opened", app.state::<UpdateState>().status());
    Ok(offer.version)
}

/// Checks on open, then every [`CHECK_INTERVAL`] (and right after a sign-in),
/// for the life of the app. A failure is recorded and the loop continues.
pub fn spawn_watcher(app: tauri::AppHandle) {
    if platform().is_none() {
        eprintln!("agentos_cowork_update event=disabled detail=update_unsupported_platform");
        return;
    }
    tauri::async_runtime::spawn(async move {
        let mut last_check: Option<Instant> = None;
        let mut last_was_signed_out = false;
        loop {
            let signed_in = app.state::<HostState>().status().authenticated;
            let now = Instant::now();
            if check_due(last_check, now, signed_in, last_was_signed_out) {
                last_was_signed_out = check(&app).await == Outcome::SignedOut;
                last_check = Some(now);
            }
            tokio::time::sleep(WATCH_TICK).await;
        }
    });
}

#[cfg(test)]
#[path = "app_update_tests.rs"]
mod tests;
