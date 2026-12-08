//! The wire half of `app_update`: what is sent to the core, how its answer and
//! the download link are judged, and when a check is due. Pure functions only,
//! so every rule is a unit test (`app_update_tests.rs`); the Tauri glue stays in
//! `app_update.rs`.

use std::time::Instant;

use serde::Deserialize;
use url::Url;

use super::{CHECK_INTERVAL, UpdateError};
use crate::http::HttpError;
use crate::ipc::IpcError;

/// The App Center VersionCode this binary was registered under (Jenkins
/// `BUILD_NUMBER`), embedded by `build.rs`; absent on a local build.
pub(super) const BUILD_CODE: Option<&str> = option_env!("COWORK_BUILD_CODE");

/// Longest release note the host forwards; remote input must be bounded.
pub(super) const MAX_NOTES_LEN: usize = 2000;
/// Longest download link accepted (a presigned URL is long, not unbounded).
pub(super) const MAX_LINK_LEN: usize = 4096;
/// Longest version string accepted from the core.
pub(super) const MAX_VERSION_LEN: usize = 64;
/// The App Center platform of this binary (`platform=` on both endpoints).
pub fn platform() -> Option<&'static str> {
    if cfg!(target_os = "macos") {
        Some("macos")
    } else if cfg!(target_os = "windows") {
        Some("windows")
    } else if cfg!(target_os = "ios") {
        Some("ios")
    } else if cfg!(target_os = "android") {
        Some("android")
    } else {
        None
    }
}

/// The embedded build code, when this is a CI build. `build.rs` refuses a
/// non-integer, so a parse failure here means "none".
pub fn build_code() -> Option<u64> {
    parse_build_code(BUILD_CODE)
}

pub(super) fn parse_build_code(raw: Option<&str>) -> Option<u64> {
    raw.and_then(|v| v.trim().parse().ok())
}

/// Query of `GET /cowork/releases/latest`. Without a build code (local build)
/// only the version is sent and the core compares semver (§Design 3).
pub fn latest_query(
    platform: &str,
    current_version: &str,
    code: Option<u64>,
) -> Vec<(&'static str, String)> {
    let mut query = vec![
        ("platform", platform.to_string()),
        ("current_version", current_version.to_string()),
    ];
    if let Some(code) = code {
        query.push(("current_code", code.to_string()));
    }
    query
}

/// Path of `GET /cowork/releases/latest` under the core base URL.
pub const LATEST_SEGMENTS: [&str; 3] = ["cowork", "releases", "latest"];

/// Path of `GET /cowork/releases/{version_id}/download-link`.
pub fn link_segments(version_id: &str) -> [&str; 4] {
    ["cowork", "releases", version_id, "download-link"]
}

/// A release on offer: kept by the host, only version + notes reach the view.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Offer {
    pub version_id: String,
    pub version: String,
    pub notes: Option<String>,
    pub force: bool,
}

/// What one check concluded.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Outcome {
    /// No usable session (never signed in, signed out, refresh rejected, 401).
    SignedOut,
    UpToDate,
    Offer(Offer),
    Failed(UpdateError),
}

/// Body of `GET /cowork/releases/latest` (contract §Design 3).
#[derive(Debug, Deserialize)]
struct LatestRelease {
    platform: String,
    version_id: Option<String>,
    version: Option<String>,
    #[serde(default)]
    release_notes: Option<String>,
    is_force: bool,
    update_available: bool,
}

/// Turns the core's answer into an [`Outcome`]. Deterministic: `update_available`
/// (computed by the core from the version code) decides whether there is an
/// offer, `is_force` whether it is a lock. `show_popup` is App Center's hint for
/// a modal popup on mobile; this app's non-modal banner shows on every offer.
pub fn parse_latest(body: &serde_json::Value, platform: &str) -> Outcome {
    let Ok(release) = LatestRelease::deserialize(body) else {
        return Outcome::Failed(UpdateError::BadResponse("shape"));
    };
    if release.platform != platform {
        return Outcome::Failed(UpdateError::BadResponse("platform"));
    }
    if !release.update_available {
        return Outcome::UpToDate;
    }
    // An offer must name what to download and what it is; anything less is a
    // broken contract, reported — never shown as "Có bản mới ?".
    let Some(version_id) = release
        .version_id
        .and_then(|id| crate::http::safe_id("version_id", &id).ok())
    else {
        return Outcome::Failed(UpdateError::BadResponse("version_id"));
    };
    let Some(version) = release.version.map(|v| v.trim().to_string()).filter(|v| {
        !v.is_empty() && v.len() <= MAX_VERSION_LEN && !v.chars().any(char::is_control)
    }) else {
        return Outcome::Failed(UpdateError::BadResponse("version"));
    };
    Outcome::Offer(Offer {
        version_id,
        version,
        notes: sanitize_notes(release.release_notes.as_deref()),
        force: release.is_force,
    })
}

/// Maps a failed call to an [`Outcome`]: no session is not an error (R-7).
pub fn classify(err: &IpcError) -> Outcome {
    match err {
        IpcError::NotAuthenticated => Outcome::SignedOut,
        IpcError::Auth(auth) if auth.is_session_expired() => Outcome::SignedOut,
        IpcError::Http(http) if http.status() == Some(401) => Outcome::SignedOut,
        IpcError::Http(http) => Outcome::Failed(check_failed(http)),
        other => Outcome::Failed(UpdateError::Check(short(&other.to_string()))),
    }
}

/// HTTP status the core answers when the link asked for is no longer the latest
/// release (`cowork_release_version_not_latest`): a newer build was published
/// after this host's last check.
pub const STALE_OFFER_STATUS: u16 = 409;

/// Whether a failed download-link call means the offer itself is stale, so the
/// host should re-check now rather than wait for the next 15-minute tick.
pub fn offer_is_stale(err: &HttpError) -> bool {
    err.status() == Some(STALE_OFFER_STATUS)
}

pub(super) fn check_failed(err: &HttpError) -> UpdateError {
    UpdateError::Check(short(&err.to_string()))
}

/// 160 characters tell "502 source failed" from "connection refused".
pub(super) fn short(text: &str) -> String {
    text.chars().take(160).collect()
}

/// Clamps and tidies a release note (remote input).
pub fn sanitize_notes(raw: Option<&str>) -> Option<String> {
    let trimmed = raw?.trim();
    // Control bytes (incl. CR) are dropped: the note ends up in a DOM text node
    // and in a log line, and a lone CR mangles the latter.
    let cleaned: String = trimmed
        .chars()
        .filter(|c| *c == '\n' || !c.is_control())
        .take(MAX_NOTES_LEN)
        .collect();
    (!cleaned.is_empty()).then_some(cleaned)
}

/// `https://<host>/…` with no credentials in it.
fn plain_https(url: &Url) -> bool {
    url.scheme() == "https"
        && url.host_str().is_some_and(|h| !h.is_empty())
        && url.username().is_empty()
        && url.password().is_none()
}

/// The link from a `{url}` body, re-checked by the host before the opener sees
/// it (R-5 is the core's check; this is the second lock). `ios` allows the
/// `itms-services://?action=download-manifest&url=https://…` form, and only it.
pub fn download_link(body: &serde_json::Value, ios: bool) -> Result<Url, UpdateError> {
    let raw = body
        .get("url")
        .and_then(serde_json::Value::as_str)
        .ok_or(UpdateError::LinkRejected("no_url"))?;
    if raw.len() > MAX_LINK_LEN || raw.chars().any(|c| c.is_whitespace() || c.is_control()) {
        return Err(UpdateError::LinkRejected("shape"));
    }
    let url = Url::parse(raw).map_err(|_| UpdateError::LinkRejected("bad_url"))?;
    match url.scheme() {
        "https" if plain_https(&url) => Ok(url),
        "https" => Err(UpdateError::LinkRejected("credentials")),
        "itms-services" if !ios => Err(UpdateError::LinkRejected("itms_not_ios")),
        "itms-services" => {
            let (mut action, mut manifest) = (None, None);
            for (key, value) in url.query_pairs() {
                let slot = match key.as_ref() {
                    "action" => &mut action,
                    "url" => &mut manifest,
                    _ => return Err(UpdateError::LinkRejected("itms_param")),
                };
                if slot.replace(value.into_owned()).is_some() {
                    return Err(UpdateError::LinkRejected("itms_param"));
                }
            }
            let manifest_ok = manifest
                .as_deref()
                .and_then(|m| Url::parse(m).ok())
                .is_some_and(|m| plain_https(&m));
            let shape_ok = url.host_str().unwrap_or_default().is_empty()
                && matches!(url.path(), "" | "/")
                && url.fragment().is_none();
            if action.as_deref() == Some("download-manifest") && manifest_ok && shape_ok {
                Ok(url)
            } else {
                Err(UpdateError::LinkRejected("itms_manifest"))
            }
        }
        _ => Err(UpdateError::LinkRejected("scheme")),
    }
}

/// Whether the watcher should run a check now.
///
/// Due on the first wake, every [`CHECK_INTERVAL`], and on the first wake after
/// the person signs in when the last check found no session — so "sign in, then
/// see the force lock" does not wait 15 minutes.
pub fn check_due(
    last_check: Option<Instant>,
    now: Instant,
    signed_in: bool,
    last_was_signed_out: bool,
) -> bool {
    match last_check {
        None => true,
        Some(_) if signed_in && last_was_signed_out => true,
        Some(at) => now.saturating_duration_since(at) >= CHECK_INTERVAL,
    }
}
