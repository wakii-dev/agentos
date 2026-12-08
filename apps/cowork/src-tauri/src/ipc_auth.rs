//! The sign-in surface: session status, sign-out, the PKCE login, and the
//! company-SSO buttons (spec `v3-sso-login` R-7).
//!
//! **SSO buttons.** The list of identity providers comes from the core's PUBLIC
//! route `GET /auth/providers` (through the same ingress base the host already
//! uses, i.e. `<core>/api/auth/providers`). That route — not the BFF's
//! `/bff/auth/providers` — because this host is a native public client that holds
//! its own tokens and talks to the core directly; the BFF is the Portal's cookie
//! token handler and is not on this host's path. One source of truth: the core
//! serves the platform allow-list the admin edits (R-8), and the BFF reads the
//! same list.
//!
//! **The hint is checked here, not trusted.** The webview may only name an alias;
//! [`auth_login`] re-fetches the allow-list and refuses an alias that is not on
//! it (or not URL-safe) BEFORE a browser tab is opened, then adds
//! `kc_idp_hint=<alias>` so Keycloak goes straight to the company login page.
//! `prompt=login` stays on the URL; Keycloak forwards it to the brokered IdP, so
//! "sign out → sign in as someone else" still works.

use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri_plugin_opener::OpenerExt as _;
use url::Url;

use crate::HostState;
use crate::auth::{self, AuthError, LoopbackRedirect, PkcePair};
use crate::http::HttpError;
use crate::ipc::IpcError;
use crate::keychain::{AuthStatus, Secret};

/// Event carrying session changes the user did not ask for: a renewal that
/// happened in the background, or a session that ended.
pub const AUTH_EVENT: &str = "cowork://auth";

/// A session change the webview did not initiate.
///
/// `error` is populated when the change was a *loss*: it is what makes an
/// expired session visible instead of the UI silently going quiet (B: "refresh
/// lỗi invalid_grant ⇒ về màn login rõ ràng (không im lặng)").
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct AuthEvent {
    pub status: AuthStatus,
    pub error: Option<String>,
}

/// Longest alias accepted — mirrors `config_infra.IDP_ALIAS_PATTERN`
/// (`^[a-z0-9][a-z0-9._-]{0,63}$`) on the core.
const MAX_ALIAS_LEN: usize = 64;
/// Longest button label accepted, in characters (core schema: 1..80).
const MAX_LABEL_CHARS: usize = 80;
/// More providers than this is not a login screen; refuse rather than render.
const MAX_PROVIDERS: usize = 16;
/// The providers call is a small public GET; do not let it hang the login card.
const PROVIDERS_TIMEOUT: Duration = Duration::from_secs(10);

/// One SSO button: what the core's `AuthProviders.providers[]` holds.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SsoProvider {
    pub alias: String,
    pub label: String,
}

/// `AuthProviders`; `authority` is not read — this host keeps its own issuer.
#[derive(Debug, Deserialize)]
struct ProvidersPayload {
    providers: Vec<SsoProvider>,
}

/// `true` when `alias` matches the core's alias pattern, so it is safe to put
/// on a URL and to echo in an error code.
pub fn is_valid_alias(alias: &str) -> bool {
    let bytes = alias.as_bytes();
    !bytes.is_empty()
        && bytes.len() <= MAX_ALIAS_LEN
        && (bytes[0].is_ascii_lowercase() || bytes[0].is_ascii_digit())
        && bytes.iter().all(|b| {
            b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'.' | b'_' | b'-')
        })
}

/// Parses `GET /auth/providers`. Fail loud: one bad entry rejects the list, so a
/// drifted contract shows up as an error instead of a half-drawn screen.
pub fn parse_providers(body: serde_json::Value) -> Result<Vec<SsoProvider>, IpcError> {
    let payload: ProvidersPayload = serde_json::from_value(body)
        .map_err(|_| IpcError::Http(HttpError::Transport("providers:shape".into())))?;
    if payload.providers.len() > MAX_PROVIDERS {
        return Err(IpcError::Http(HttpError::Transport(
            "providers:too_many".into(),
        )));
    }
    for provider in &payload.providers {
        let label = provider.label.trim();
        if !is_valid_alias(&provider.alias)
            || label.is_empty()
            || label.chars().count() > MAX_LABEL_CHARS
        {
            return Err(IpcError::Http(HttpError::Transport(
                "providers:entry".into(),
            )));
        }
    }
    Ok(payload.providers)
}

/// Accepts `alias` only when it is URL-safe AND on the allow-list.
pub fn require_listed(alias: &str, allowed: &[SsoProvider]) -> Result<(), IpcError> {
    if !is_valid_alias(alias) {
        return Err(IpcError::InvalidRequest("idp_invalid".into()));
    }
    if !allowed.iter().any(|p| p.alias == alias) {
        return Err(IpcError::InvalidRequest(format!("idp_unknown:{alias}")));
    }
    Ok(())
}

/// Adds `kc_idp_hint` to an authorization URL built by [`auth::authorize_url`].
pub fn with_idp_hint(mut url: Url, alias: &str) -> Url {
    url.query_pairs_mut().append_pair("kc_idp_hint", alias);
    url
}

async fn fetch_providers(state: &HostState) -> Result<Vec<SsoProvider>, IpcError> {
    let core = state.core();
    let url = core.config().endpoint(&["auth", "providers"])?;
    // Public route: no bearer — there is no session yet on the login screen.
    let request = core.shared().get(url).timeout(PROVIDERS_TIMEOUT);
    parse_providers(core.json("auth.providers", request).await?)
}

/// `auth_providers` — the SSO buttons for the login card.
#[tauri::command]
pub async fn auth_providers(
    state: tauri::State<'_, HostState>,
) -> Result<Vec<SsoProvider>, IpcError> {
    fetch_providers(&state).await
}

/// `auth_status` — session facts only; a token is never part of the answer.
#[tauri::command]
pub fn auth_status(state: tauri::State<'_, HostState>) -> AuthStatus {
    state.status()
}

/// `auth_sign_out` — forget the session in memory and in the keychain, then end
/// the Keycloak SSO session of the system browser (GitLab #2804).
///
/// The local sign-out never depends on the browser: offline, or with no browser
/// to open, the host still forgets the person and only a log line is left.
#[tauri::command]
pub fn auth_sign_out(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
) -> Result<AuthStatus, IpcError> {
    let id_token = state.take_id_token();
    let local = state.sign_out();
    end_sso_session(&app, id_token.as_ref());
    local?;
    Ok(state.status())
}

impl HostState {
    /// The id_token of the live session, taken out (memory only) for the logout.
    fn take_id_token(&self) -> Option<Secret> {
        self.session
            .lock()
            .expect("session lock poisoned")
            .take_id_token()
    }
}

/// Opens the realm's logout page from the HOST, never via the webview. Best
/// effort by design: a failure is logged by code only — the opener's message
/// could echo the URL, and the URL carries the `id_token_hint`.
fn end_sso_session(app: &tauri::AppHandle, id_token: Option<&Secret>) {
    let opened = auth::OidcConfig::from_env()
        .and_then(|config| auth::logout_url(&config, id_token))
        .and_then(|url| {
            app.opener()
                .open_url(url.as_str(), None::<&str>)
                .map_err(|e| AuthError::BrowserOpen(e.to_string()))
        });
    if let Err(err) = opened {
        eprintln!(
            "agentos_cowork_auth event=sso_logout_skipped detail={}",
            err.code()
        );
    }
}

/// `auth_login_cancel` — ends a login still waiting for the browser. The wait
/// returns `login_cancelled` within a tick and closes its loopback listener; a
/// no-op when nothing is waiting.
#[tauri::command]
pub fn auth_login_cancel() {
    auth::LOGIN_GATE.cancel();
}

/// `auth_login` — Authorization Code + PKCE (S256) in the system browser.
///
/// Tries the stored refresh token first so clicking "sign in" after a restart is
/// silent. The browser is only opened when there is nothing to renew.
///
/// `idp` names a company IdP from [`auth_providers`]; it is re-checked against
/// the allow-list before anything else happens. `None` is the realm's own form.
#[tauri::command]
pub async fn auth_login(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    idp: Option<String>,
) -> Result<AuthStatus, IpcError> {
    // Supersedes a login still waiting (its wait ends as cancelled); this
    // ticket in turn goes stale on "Huỷ" or on the next login.
    let ticket = auth::LOGIN_GATE.begin();
    if let Some(alias) = idp.as_deref() {
        require_listed(alias, &fetch_providers(&state).await?)?;
    }
    // One renewal path for the keeper, the lazy bearer and this command, so a
    // dead credential is dropped in exactly one place.
    match state.renew().await {
        Ok(status) => return Ok(status),
        // Nothing stored, or the realm rejected what was stored: fall through to
        // the interactive flow. Any other failure (realm down, no network) is
        // reported rather than answered with a browser window that will fail
        // the same way.
        Err(IpcError::NotAuthenticated) => {}
        Err(IpcError::Auth(err)) if err.is_session_expired() => {}
        Err(err) => return Err(err),
    }

    let config = auth::OidcConfig::from_env()?;
    // The system browser resolves names with its own resolver, so the host's
    // DNS pin does not reach it. Checked before a tab is opened: a named error
    // with the remedy is actionable, a browser DNS page is not.
    if !auth::system_resolves(config.host(), config.port()) {
        return Err(AuthError::BrowserDns(auth::browser_dns_remedy(config.host())).into());
    }
    let client = auth::oidc_client(&config)?;

    let pkce = PkcePair::generate();
    let expected_state = auth::random_token();
    // Bind before opening the browser: the redirect must have somewhere to land.
    let redirect = LoopbackRedirect::bind()?;
    let redirect_uri = redirect.redirect_uri().to_string();
    let mut url = auth::authorize_url(&config, &pkce, &expected_state, &redirect_uri)?;
    if let Some(alias) = idp.as_deref() {
        url = with_idp_hint(url, alias);
    }

    ticket.check()?;
    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|e| AuthError::BrowserOpen(e.to_string()))?;

    // tiny_http blocks; keep it off the async runtime's worker threads. The
    // wait checks the ticket every tick, so "Huỷ" ends it within a second.
    let (code, ticket) = tokio::task::spawn_blocking(move || {
        redirect
            .wait_for_code(&expected_state, &ticket)
            .map(|code| (code, ticket))
    })
    .await
    .map_err(|e| IpcError::Host(format!("callback_task:{e}")))??;

    let tokens =
        auth::exchange_code(&client, &config, &code, &pkce.verifier, &redirect_uri).await?;
    // Cancelled or superseded during the exchange: these tokens are not adopted.
    ticket.check()?;
    state.adopt(tokens)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn listed() -> Vec<SsoProvider> {
        parse_providers(serde_json::json!({
            "authority": "https://kc.example.com/realms/ain-dev",
            "providers": [
                {"alias": "frt-identity", "label": "FPTShop"},
                {"alias": "frt-identity-lc", "label": "Long Châu"}
            ]
        }))
        .expect("the core's documented shape parses")
    }

    fn authorize() -> Url {
        let config =
            auth::OidcConfig::new("https://kc.example.com/realms/ain-dev", auth::CLIENT_ID)
                .unwrap();
        auth::authorize_url(
            &config,
            &PkcePair::generate(),
            "st-1",
            "http://127.0.0.1:5531/callback",
        )
        .unwrap()
    }

    #[test]
    fn the_authorize_url_carries_the_idp_hint() {
        let alias = "frt-identity-lc";
        require_listed(alias, &listed()).expect("listed alias is accepted");
        let url = with_idp_hint(authorize(), alias);
        let pairs: Vec<(String, String)> = url.query_pairs().into_owned().collect();
        let hints: Vec<_> = pairs.iter().filter(|(k, _)| k == "kc_idp_hint").collect();
        assert_eq!(hints.len(), 1, "{url}");
        assert_eq!(hints[0].1, alias);
        // The rest of the PKCE request is untouched.
        for key in ["client_id", "code_challenge", "state", "redirect_uri"] {
            assert!(pairs.iter().any(|(k, _)| k == key), "{key} missing: {url}");
        }
        assert!(pairs.contains(&("prompt".into(), "login".into())));
        // No hint unless asked: the realm's own form stays the default login.
        assert!(!authorize().as_str().contains("kc_idp_hint"));
    }

    #[test]
    fn an_alias_off_the_allow_list_is_rejected() {
        let allowed = listed();
        let err = require_listed("evil-idp", &allowed).unwrap_err();
        assert_eq!(err.to_string(), "invalid_request:idp_unknown:evil-idp");
        // Prefix of a listed alias is still not listed.
        assert!(require_listed("frt-identity-l", &allowed).is_err());
        // Not URL-safe → refused without being echoed.
        for bad in [
            "",
            "FRT",
            "frt identity",
            "a&kc_idp_hint=x",
            "-x",
            &"a".repeat(65),
        ] {
            let err = require_listed(bad, &allowed).unwrap_err();
            assert_eq!(err.to_string(), "invalid_request:idp_invalid", "{bad:?}");
        }
        // An empty allow-list accepts nothing.
        assert!(require_listed("frt-identity", &[]).is_err());
    }

    #[test]
    fn a_cancelled_login_reaches_the_webview_as_login_cancelled() {
        // The webview tells "Huỷ" from a failure by this exact string.
        let err = IpcError::from(AuthError::Cancelled);
        assert_eq!(err.code(), "login_cancelled");
        assert_eq!(
            serde_json::to_value(&err).unwrap(),
            serde_json::json!("login_cancelled")
        );
    }

    #[test]
    fn a_drifted_providers_payload_fails_loud() {
        for body in [
            serde_json::json!({"providers": [{"alias": "BAD ALIAS", "label": "x"}]}),
            serde_json::json!({"providers": [{"alias": "ok", "label": "  "}]}),
            serde_json::json!({"providers": [{"alias": "ok", "label": "x", "enabled": true}]}),
            serde_json::json!({"providers": "frt-identity"}),
            serde_json::json!({}),
        ] {
            assert!(parse_providers(body.clone()).is_err(), "{body}");
        }
        assert_eq!(
            parse_providers(serde_json::json!({"authority": "x", "providers": []})).unwrap(),
            vec![]
        );
    }
}
