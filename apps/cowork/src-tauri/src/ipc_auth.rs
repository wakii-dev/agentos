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
use tauri::Manager as _;
use tauri_plugin_opener::OpenerExt as _;
use url::Url;

use crate::HostState;
use crate::auth::{self, AuthError, CompanySignIn, LoopbackRedirect, PkcePair};
use crate::http::{CoreClient, HttpError};
use crate::ipc::IpcError;
use crate::keychain::{AuthStatus, Secret};
use crate::sign_in::now_s;

/// Tries to tell the core about a new sign-in ([`resume_after_sign_in`]): the wait
/// doubles up to the cap, so a rollout of some minutes does not lose it.
const ANNOUNCE_TRIES: u32 = 14;
const ANNOUNCE_FIRST: Duration = Duration::from_secs(3);
const ANNOUNCE_CAP: Duration = Duration::from_secs(60);

/// A person waits behind the company sign-in question, so it gives up early.
const COMPANY_TIMEOUT: Duration = Duration::from_secs(5);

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
    /// What happened (`restore`, `renew`, `ended`, …): a renewal is not a new sign-in.
    pub event: String,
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
/// the SSO session of the system browser (GitLab #2804) and this app's own Keycloak
/// session (#3301), in that order (#3374).
///
/// The local sign-out never depends on the browser: offline, or with no browser
/// to open, the host still forgets the person and only a log line is left.
#[tauri::command]
pub fn auth_sign_out(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
) -> Result<AuthStatus, IpcError> {
    // A login still waiting in the browser must not sign the person back in.
    auth::LOGIN_GATE.cancel();
    let id_token = state.take_id_token();
    // Nothing is ended on the realm, not even by the keeper, until the browser is back.
    let (local, browser_busy) = state.sign_out_held();
    let back = end_sso_session(&app, id_token.as_ref());
    tauri::async_runtime::spawn(async move {
        if let Some((listener, expected_state)) = back {
            let came_back =
                tokio::task::spawn_blocking(move || listener.wait_for_sign_out(&expected_state))
                    .await
                    .unwrap_or(false);
            if !came_back {
                eprintln!("agentos_cowork_auth event=sso_logout_not_back");
            }
        }
        drop(browser_busy);
        end_old_sessions_now(&app).await;
    });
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

/// Opens the realm's logout page from the HOST, never via the webview, with a way back to
/// a loopback listener: the listener and the `state` it waits for, or `None` when nothing
/// will come back (no listener, or no browser opened). Best effort by design: a failure is
/// logged by code only — the opener's message could echo the URL, and the URL carries the
/// `id_token_hint`.
fn end_sso_session(
    app: &tauri::AppHandle,
    id_token: Option<&Secret>,
) -> Option<(LoopbackRedirect, String)> {
    let listener = LoopbackRedirect::bind_sign_out()
        .inspect_err(|err| {
            eprintln!(
                "agentos_cowork_auth event=sso_logout_no_way_back detail={}",
                err.code()
            );
        })
        .ok();
    let expected_state = auth::random_token();
    let back = listener
        .as_ref()
        .map(|l| (l.redirect_uri(), expected_state.as_str()));
    let opened = auth::OidcConfig::from_env()
        .and_then(|config| auth::logout_url(&config, id_token, back))
        .and_then(|url| {
            app.opener()
                .open_url(url.as_str(), None::<&str>)
                .map_err(|e| AuthError::BrowserOpen(e.to_string()))
        });
    match opened {
        Ok(()) => listener.map(|l| (l, expected_state)),
        Err(err) => {
            eprintln!(
                "agentos_cowork_auth event=sso_logout_skipped detail={}",
                err.code()
            );
            None
        }
    }
}

/// Ends the sessions no longer used without making the person wait; what fails is tried
/// again by the keeper.
fn end_old_sessions_soon(app: tauri::AppHandle) {
    tauri::async_runtime::spawn(async move { end_old_sessions_now(&app).await });
}

async fn end_old_sessions_now(app: &tauri::AppHandle) {
    if let Ok(config) = auth::OidcConfig::from_env() {
        app.state::<HostState>().end_old_sessions(&config).await;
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
    sign_in_in_browser(app, &state, ticket, idp).await
}

/// `company_sign_in` — would a call to a company system be let through now? A fact for
/// the screen, never a token. Anything that cannot be found out is `unknown`.
#[tauri::command]
pub async fn company_sign_in(
    state: tauri::State<'_, HostState>,
) -> Result<CompanySignIn, IpcError> {
    let found = tokio::time::timeout(COMPANY_TIMEOUT, ask_company_sign_in(&state));
    found.await.unwrap_or(Ok(CompanySignIn::Unknown))
}

async fn ask_company_sign_in(state: &HostState) -> Result<CompanySignIn, IpcError> {
    let bearer = state.bearer().await?;
    let now = now_s();
    // A password sign-in has no company sign-in to renew; a new one is as good as it gets.
    let alias = auth::identity_provider(&bearer).filter(|alias| is_valid_alias(alias));
    let Some(alias) = alias.filter(|_| state.current_sign_in().is_some_and(|s| !s.just_made(now)))
    else {
        return Ok(CompanySignIn::Unknown);
    };
    let config = auth::OidcConfig::from_env()?;
    let client = auth::oidc_client(&config)?;
    let found = auth::company_sign_in(&client, &config, &alias, &bearer, now).await;
    Ok(found.unwrap_or(CompanySignIn::Unknown))
}

/// `company_sign_in_again` — the company login page, through the IdP this person used,
/// although this app's own session still works. The webview names nothing.
#[tauri::command]
pub async fn company_sign_in_again(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
) -> Result<AuthStatus, IpcError> {
    let ticket = auth::LOGIN_GATE.begin();
    let alias = auth::identity_provider(&state.bearer().await?)
        .ok_or_else(|| IpcError::InvalidRequest("idp_invalid".into()))?;
    require_listed(&alias, &fetch_providers(&state).await?)?;
    let status = sign_in_in_browser(app.clone(), &state, ticket, Some(alias)).await?;
    // Someone else may have signed in: the whole window must know, not just the asker.
    crate::publish_auth(&app, "sign_in_again", status.clone(), None);
    Ok(status)
}

/// The interactive part both logins share: browser, code, tokens, and what follows.
async fn sign_in_in_browser(
    app: tauri::AppHandle,
    state: &HostState,
    ticket: auth::LoginTicket,
    idp: Option<String>,
) -> Result<AuthStatus, IpcError> {
    let signing_in = state.signing_in();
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
    if let Err(cancelled) = ticket.check() {
        state.discard(tokens);
        return Err(cancelled.into());
    }
    let status = state.adopt(tokens)?;
    drop(signing_in);
    end_old_sessions_soon(app.clone());
    resume_after_sign_in(app);
    Ok(status)
}

/// `POST /auth/company-sign-in` — the person signed in just now, so the runs that
/// stopped because their company sign-in had run out may go on (#3310). The answer is
/// how many did. Only the bearer goes up; the refresh token stays in the keychain.
pub async fn announce_sign_in(core: &CoreClient, bearer: &str) -> Result<u64, IpcError> {
    let request = core.request(
        reqwest::Method::POST,
        &["auth", "company-sign-in"],
        bearer,
        &[],
    )?;
    let body = core.json("auth.company_sign_in", request).await?;
    body.get("resumed")
        .and_then(serde_json::Value::as_u64)
        .ok_or_else(|| IpcError::Host("company_sign_in_answer".into()))
}

/// The same question gets the same answer: the server refused it. A timeout, a quota
/// or a server fault (408, 429, 5xx) may pass.
fn is_final(err: &IpcError) -> bool {
    matches!(err, IpcError::Http(http)
        if http.status().is_some_and(|s| (400..500).contains(&s) && s != 408 && s != 429))
}

/// Tells the core in the background: the sign-in stands whatever the answer is. A
/// waiting run depends on this call, so it is tried again when the network fails;
/// a refusal (an older server has no such route) is final.
fn resume_after_sign_in(app: tauri::AppHandle) {
    tauri::async_runtime::spawn(async move {
        let mut last = String::new();
        let mut wait = ANNOUNCE_FIRST;
        for _ in 0..ANNOUNCE_TRIES {
            let state = app.state::<HostState>();
            let outcome = match state.bearer().await {
                Ok(bearer) => announce_sign_in(state.core(), &bearer).await,
                Err(err) => Err(err),
            };
            let Err(err) = outcome else { return };
            last = err.to_string();
            if is_final(&err) || !state.status().authenticated {
                break; // the same answer next time, or signed out again
            }
            tokio::time::sleep(wait).await;
            wait = (wait * 2).min(ANNOUNCE_CAP);
        }
        crate::edge::observe("company_sign_in_failed", &last);
    });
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

    /// One scripted answer; what the core was sent: `(method, path, bearer, body)`.
    async fn announced(status: u16, answer: &'static str) -> (Result<u64, IpcError>, [String; 4]) {
        let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
        let base = format!("http://{}/api", server.server_addr().to_ip().unwrap());
        let seen = std::thread::spawn(move || {
            let mut request = server.recv().unwrap();
            let mut body = String::new();
            request.as_reader().read_to_string(&mut body).unwrap();
            let bearer = request
                .headers()
                .iter()
                .find(|h| h.field.equiv("Authorization"))
                .map(|h| h.value.to_string())
                .unwrap_or_default();
            let sent = [
                request.method().to_string(),
                request.url().to_string(),
                bearer,
                body,
            ];
            let reply = tiny_http::Response::from_string(answer).with_status_code(status);
            request.respond(reply).unwrap();
            sent
        });
        let core = CoreClient::new(crate::http::HostConfig::new(&base).unwrap()).unwrap();
        let outcome = announce_sign_in(&core, "access-1").await;
        (outcome, seen.join().unwrap())
    }

    #[tokio::test]
    async fn a_sign_in_is_announced_with_the_bearer_alone() {
        let (outcome, sent) = announced(200, r#"{"resumed": 2}"#).await;
        assert_eq!(outcome.unwrap(), 2);
        assert_eq!(
            sent,
            ["POST", "/api/auth/company-sign-in", "Bearer access-1", ""]
        );
        // An older server has no such route; an answer of another shape is no answer.
        let (outcome, _) = announced(404, r#"{"detail": "Not Found"}"#).await;
        assert!(is_final(&outcome.unwrap_err()));
        for status in [408, 429, 503] {
            let (outcome, _) = announced(status, "{}").await;
            assert!(!is_final(&outcome.unwrap_err()), "{status}");
        }
        assert!(announced(200, "{}").await.0.is_err());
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
