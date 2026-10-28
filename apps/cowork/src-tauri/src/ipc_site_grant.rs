//! "Cho phép Cowork đọc <origin>?" (spec cowork-sheet-row-enrich Q1, H9), on the
//! same B-P0-5 footing as approvals and write confirmations (`crate::ipc`):
//!
//! * the main window may only ASK the host to open its decision window for one
//!   site ([`site_grant_review`]); the host validates the origin, remembers the
//!   question, and emits it to the host-owned `approval` window
//!   ([`SITE_GRANT_REVIEW_EVENT`]);
//! * the answer ([`site_grant_decide_native`]) is granted to that window only
//!   (`capabilities/approval.json`), re-checked by label, and must be the answer
//!   to a question the host itself asked — same request id, same origin, once;
//! * on "allow" the HOST calls `POST /devices/site-grants {origin}` with its own
//!   bearer (a `read`-only grant: the server re-signs the machine's pack with the
//!   origin in `allowlist.read_origins`, which the enforcer honours for read jobs
//!   only — `crate::web_scope`), then tells the main window
//!   ([`SITE_GRANT_DECIDED_EVENT`]). "Không" tells it `granted: false`.
//!
//! The main window cannot emit (capabilities), so it can neither forge the
//! question shown nor the answer heard.
//!
//! Taking a grant back (R-5, "Máy này") lives in the MAIN window: listing the
//! person's own live grants ([`site_grants_list`]) and revoking one
//! ([`site_grant_revoke`]) only ever REDUCE what Cowork may do, so neither is a
//! decision. The server re-signs the machine's pack on revoke; the host only
//! makes the call with its own bearer.

use std::collections::VecDeque;
use std::sync::Mutex;

use serde::Serialize;
use tauri::{Emitter, Manager as _};
use url::Url;

use crate::http::safe_id;
use crate::ipc::{IpcError, assert_decision_window};
use crate::{APPROVAL_WINDOW, HostState, MAIN_WINDOW};

/// Host → decision window: the site to ask about.
pub const SITE_GRANT_REVIEW_EVENT: &str = "cowork://review-site-grant";
/// Host → main window: what the person answered.
pub const SITE_GRANT_DECIDED_EVENT: &str = "cowork://site-grant-decided";
/// Most questions the host keeps open at once; the oldest is dropped beyond it.
pub const MAX_PENDING: usize = 16;

/// One question: shown in the decision window, answered once.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SitePrompt {
    pub request_id: String,
    pub origin: String,
}

/// The answer, as the main window hears it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SiteDecided {
    pub request_id: String,
    pub origin: String,
    pub granted: bool,
}

/// Questions asked and not answered yet (process-wide: the decision window is one).
static PENDING: Mutex<VecDeque<SitePrompt>> = Mutex::new(VecDeque::new());

/// `scheme://host[:port]` — the server's `site_grants.normalise_origin` form
/// (http/https only; host lower-cased + punycode; default port dropped; a
/// trailing `/` accepted; any path, query, fragment, user-info or whitespace
/// refused), so the origin shown is the origin granted.
pub fn normalise_origin(raw: &str) -> Result<String, IpcError> {
    let bad = |why: &str| IpcError::InvalidRequest(format!("origin_{why}"));
    if raw.is_empty() || raw.len() > 2048 || raw.chars().any(char::is_whitespace) {
        return Err(bad("shape"));
    }
    let url = Url::parse(raw).map_err(|_| bad("parse"))?;
    if !crate::jobs::NAVIGABLE_SCHEMES.contains(&url.scheme()) {
        return Err(bad("scheme"));
    }
    let bare = url.path() == "/" && url.query().is_none() && url.fragment().is_none();
    let anonymous = url.username().is_empty() && url.password().is_none();
    let has_host = url
        .host_str()
        .is_some_and(|h| !h.trim_end_matches('.').is_empty());
    if !bare || !anonymous || !has_host {
        return Err(bad("not_an_origin"));
    }
    let mut url = url;
    if let Some(host) = url.host_str().map(str::to_string)
        && host.ends_with('.')
    {
        url.set_host(Some(host.trim_end_matches('.')))
            .map_err(|_| bad("host"))?;
    }
    Ok(url.origin().ascii_serialization())
}

/// Validates and remembers a question; the oldest is forgotten past [`MAX_PENDING`].
pub fn ask(request_id: &str, origin: &str) -> Result<SitePrompt, IpcError> {
    let prompt = SitePrompt {
        request_id: safe_id("request_id", request_id)?,
        origin: normalise_origin(origin)?,
    };
    let mut pending = PENDING.lock().expect("site grant lock poisoned");
    pending.retain(|p| p.request_id != prompt.request_id);
    if pending.len() >= MAX_PENDING {
        pending.pop_front();
    }
    pending.push_back(prompt.clone());
    Ok(prompt)
}

/// Takes the question being answered — refused unless the host asked exactly it.
pub fn take(request_id: &str, origin: &str) -> Result<SitePrompt, IpcError> {
    let request_id = safe_id("request_id", request_id)?;
    let origin = normalise_origin(origin)?;
    let mut pending = PENDING.lock().expect("site grant lock poisoned");
    let at = pending
        .iter()
        .position(|p| p.request_id == request_id && p.origin == origin)
        .ok_or_else(|| IpcError::InvalidRequest(format!("site_grant_not_pending:{request_id}")))?;
    Ok(pending.remove(at).expect("index from position"))
}

/// Puts a question back after the grant call failed, so the person can retry.
fn restore(prompt: SitePrompt) {
    let mut pending = PENDING.lock().expect("site grant lock poisoned");
    if pending.len() >= MAX_PENDING {
        pending.pop_front();
    }
    pending.push_back(prompt);
}

/// `POST /devices/site-grants {origin}` with the person's bearer; the answer
/// must name a grant (fail loud otherwise — "granted" with nothing stored would
/// let the job fail later with no reason).
pub async fn grant(
    core: &crate::http::CoreClient,
    bearer: &str,
    origin: &str,
) -> Result<(), IpcError> {
    let request = core
        .request(
            reqwest::Method::POST,
            &["devices", "site-grants"],
            bearer,
            &[],
        )?
        .json(&serde_json::json!({ "origin": origin }));
    let body = core.json("site_grants.grant", request).await?;
    let named = body
        .get("grant")
        .and_then(|g| g.get("grant_id"))
        .and_then(|v| v.as_str())
        .is_some_and(|id| !id.is_empty());
    if !named {
        return Err(IpcError::Host("site_grant_answer_without_grant".into()));
    }
    Ok(())
}

/// `site_grant_review` — open the host-owned decision window on one site. The
/// main window supplies the request id and the origin; the host shows what it
/// validated, nothing else.
#[tauri::command]
pub async fn site_grant_review(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    request_id: String,
    origin: String,
) -> Result<(), IpcError> {
    // Signed in first: a question whose answer cannot be stored is not asked.
    state.bearer().await?;
    let prompt = ask(&request_id, &origin)?;
    let window = app
        .get_webview_window(APPROVAL_WINDOW)
        .ok_or_else(|| IpcError::Host(format!("window_missing:{APPROVAL_WINDOW}")))?;
    app.emit_to(APPROVAL_WINDOW, SITE_GRANT_REVIEW_EVENT, &prompt)
        .map_err(|e| IpcError::Host(format!("emit:{e}")))?;
    crate::ipc::approval_window::showing(crate::ipc::approval_window::Shown::SiteGrant(prompt));
    window
        .show()
        .and_then(|()| window.set_focus())
        .map_err(|e| IpcError::Host(format!("window_show:{e}")))?;
    Ok(())
}

/// `site_grant_decide_native` — the person's answer. Reachable only from the
/// host-owned `approval` window: by capability and by [`assert_decision_window`].
#[tauri::command]
pub async fn site_grant_decide_native(
    app: tauri::AppHandle,
    window: tauri::Window,
    state: tauri::State<'_, HostState>,
    request_id: String,
    origin: String,
    allow: bool,
) -> Result<SiteDecided, IpcError> {
    assert_decision_window(window.label())?;
    let prompt = take(&request_id, &origin)?;
    if allow {
        let outcome = match state.bearer().await {
            Ok(bearer) => grant(state.core(), &bearer, &prompt.origin).await,
            Err(err) => Err(err),
        };
        if let Err(err) = outcome {
            restore(prompt);
            return Err(err);
        }
    }
    let decided = answer(prompt, allow);
    announce(&app, &decided)?;
    Ok(decided)
}

/// The answer to a question taken from [`PENDING`] — the ONE shape for "Cho phép",
/// "Không" and closing the decision window (TD-1936, `crate::ipc::approval_window`).
pub fn answer(prompt: SitePrompt, granted: bool) -> SiteDecided {
    SiteDecided {
        request_id: prompt.request_id,
        origin: prompt.origin,
        granted,
    }
}

/// Tells the main window what the person answered ([`SITE_GRANT_DECIDED_EVENT`]).
pub fn announce<R: tauri::Runtime>(
    emitter: &impl Emitter<R>,
    decided: &SiteDecided,
) -> Result<(), IpcError> {
    emitter
        .emit_to(MAIN_WINDOW, SITE_GRANT_DECIDED_EVENT, decided)
        .map_err(|e| IpcError::Host(format!("emit:{e}")))
}

/// One live read grant, as the main window lists it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SiteGrantRow {
    pub grant_id: String,
    pub origin: String,
    /// The server's timestamp, as sent (the webview formats it).
    pub granted_at: Option<String>,
}

/// `dsg_<16 hex>` — the server's grant id; anything else never reaches a URL.
pub fn grant_id(raw: &str) -> Result<String, IpcError> {
    let hex = raw.strip_prefix("dsg_").unwrap_or_default();
    let ok = hex.len() == 16 && hex.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'));
    if ok {
        Ok(raw.to_string())
    } else {
        Err(IpcError::InvalidRequest("grant_id_shape".into()))
    }
}

/// Reads `{"items": [SiteGrant]}`: live grants only (`revoked_at` null). An
/// answer without `items` is refused loud — an empty list would tell the
/// person they granted nothing when the host simply could not read it. A row
/// whose id or origin is malformed is skipped (it could not be revoked anyway).
pub fn read_grants(body: &serde_json::Value) -> Result<Vec<SiteGrantRow>, IpcError> {
    let items = body
        .get("items")
        .and_then(|v| v.as_array())
        .ok_or_else(|| IpcError::Host("site_grants_answer_without_items".into()))?;
    Ok(items
        .iter()
        .filter(|g| g.get("revoked_at").is_none_or(serde_json::Value::is_null))
        .filter_map(|g| {
            let id = grant_id(g.get("grant_id")?.as_str()?).ok()?;
            let origin = normalise_origin(g.get("origin")?.as_str()?).ok()?;
            let granted_at = g
                .get("granted_at")
                .and_then(|v| v.as_str())
                .map(str::to_string);
            Some(SiteGrantRow {
                grant_id: id,
                origin,
                granted_at,
            })
        })
        .collect())
}

/// `GET /devices/site-grants` with the person's bearer (their own grants only).
pub async fn list(
    core: &crate::http::CoreClient,
    bearer: &str,
) -> Result<Vec<SiteGrantRow>, IpcError> {
    let request = core.request(
        reqwest::Method::GET,
        &["devices", "site-grants"],
        bearer,
        &[],
    )?;
    read_grants(&core.json("site_grants.list", request).await?)
}

/// `DELETE /devices/site-grants/{id}` with the person's bearer. The answer must
/// name the same grant (a 200 about another one is not a revoke of this one).
pub async fn revoke(
    core: &crate::http::CoreClient,
    bearer: &str,
    id: &str,
) -> Result<(), IpcError> {
    let id = grant_id(id)?;
    let request = core.request(
        reqwest::Method::DELETE,
        &["devices", "site-grants", &id],
        bearer,
        &[],
    )?;
    let body = core.json("site_grants.revoke", request).await?;
    let same = body
        .get("grant")
        .and_then(|g| g.get("grant_id"))
        .and_then(|v| v.as_str())
        == Some(id.as_str());
    if !same {
        return Err(IpcError::Host("site_grant_revoke_answer_mismatch".into()));
    }
    Ok(())
}

/// `site_grants_list` — the person's live site read grants ("Máy này", R-5).
#[tauri::command]
pub async fn site_grants_list(
    state: tauri::State<'_, HostState>,
) -> Result<Vec<SiteGrantRow>, IpcError> {
    let bearer = state.bearer().await?;
    list(state.core(), &bearer).await
}

/// `site_grant_revoke` — take one grant back. Main window: it only reduces
/// permission; Cowork asks again next time a job needs the site.
#[tauri::command]
pub async fn site_grant_revoke(
    state: tauri::State<'_, HostState>,
    grant_id: String,
) -> Result<(), IpcError> {
    // Validated before the bearer is fetched: a hostile id costs nothing.
    let id = self::grant_id(&grant_id)?;
    let bearer = state.bearer().await?;
    revoke(state.core(), &bearer, &id).await
}

#[cfg(test)]
#[path = "ipc_site_grant_tests.rs"]
mod tests;
