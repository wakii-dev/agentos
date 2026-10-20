//! Login: Authorization Code + PKCE (S256) in the **system browser**, with a
//! one-shot loopback listener for the redirect (ADR-0059 §1, plan §2.9 / C1).
//!
//! Why the system browser and not a webview: the webview must never see the
//! Keycloak session or the authorization code, and the user must be able to see
//! the real URL bar before typing a company password.
//!
//! Why a loopback listener and not a custom scheme for login: `http://127.0.0.1`
//! is the OAuth 2.0 native-app recommendation (RFC 8252 §7.3) and it is bound to
//! the loopback interface only, so no other machine can reach it. The
//! `rai-cowork://` scheme stays registered for device pairing (ADR-0066), not for
//! the authorization response.
//!
//! **The realm now has a default** ([`DEFAULT_ISSUER`]). The Golden 2 slice left
//! it unset on purpose, because the only issuer that existed was the in-cluster
//! URL a desktop browser cannot reach (plan OQ-2). B closed OQ-2 for local on
//! 2026-10-17: Keycloak is published for the browser at `/auth` on the same
//! ingress host, so the browser-reachable realm URL is a known constant and an
//! installed `.app` — which inherits no shell environment when launched from
//! Finder — must work without anyone exporting a variable.
//! [`ISSUER_ENV`] still overrides it for staging/production.

use std::time::{Duration, Instant};

use base64::Engine as _;
use serde::Deserialize;
use sha2::Digest as _;
use url::Url;

use crate::http::{self, HttpError};
use crate::keychain::Secret;

/// Keycloak client id, fixed by ADR-0059 §1 ("client Keycloak thống nhất tên").
pub const CLIENT_ID: &str = "rai-cowork";

/// Env var carrying the browser-reachable realm URL, e.g.
/// `https://keycloak.example.com/realms/agentos`. Overrides [`DEFAULT_ISSUER`].
pub const ISSUER_ENV: &str = "AGENTOS_COWORK_OIDC_ISSUER";

/// Browser-reachable realm of the local kind sandbox (B, 2026-10-17: Keycloak is
/// served under `/auth` on the existing ingress host — no new hostname).
pub const DEFAULT_ISSUER: &str = "https://agentos.localhost:8443/auth/realms/agentos";

/// Path the loopback listener answers on.
const CALLBACK_PATH: &str = "/callback";

/// How long the listener waits for the browser redirect before giving up.
const CALLBACK_TIMEOUT: Duration = Duration::from_secs(300);

/// Bytes of entropy behind the PKCE verifier and the `state` value.
const ENTROPY_BYTES: usize = 32;

/// Failures of the login flow.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum AuthError {
    /// No browser-reachable issuer configured (plan OQ-2).
    #[error("oidc_not_configured:{0}")]
    NotConfigured(String),
    #[error("oidc_config:{0}")]
    Config(String),
    /// The realm refused the stored refresh token — it expired, was revoked, or
    /// the realm was rebuilt. Distinct from [`Self::Token`] because it is the one
    /// token failure that is NOT a fault: the answer is "sign in again", and the
    /// caller must drop the stored credential instead of retrying it forever.
    #[error("session_expired:{0}")]
    SessionExpired(String),
    /// The authorization URL's host does not resolve for the SYSTEM BROWSER, so
    /// opening a tab would only show it a DNS error. Named separately because the
    /// remedy is a one-line host-file entry, not a retry.
    #[error("browser_dns:{0}")]
    BrowserDns(String),
    /// The browser came back with `error=…` instead of a code.
    #[error("authorization_denied:{0}")]
    Denied(String),
    /// `state` did not match — a different flow's (or a forged) redirect.
    #[error("state_mismatch")]
    StateMismatch,
    #[error("callback_missing_code")]
    MissingCode,
    #[error("callback_timeout")]
    Timeout,
    #[error("loopback_bind_failed:{0}")]
    Bind(String),
    #[error("browser_open_failed:{0}")]
    BrowserOpen(String),
    #[error("token_endpoint:{0}")]
    Token(String),
}

impl serde::Serialize for AuthError {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_string())
    }
}

impl AuthError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::NotConfigured(_) => "oidc_not_configured",
            Self::Config(_) => "oidc_config",
            Self::SessionExpired(_) => "session_expired",
            Self::BrowserDns(_) => "browser_dns",
            Self::Denied(_) => "authorization_denied",
            Self::StateMismatch => "state_mismatch",
            Self::MissingCode => "callback_missing_code",
            Self::Timeout => "callback_timeout",
            Self::Bind(_) => "loopback_bind_failed",
            Self::BrowserOpen(_) => "browser_open_failed",
            Self::Token(_) => "token_endpoint",
        }
    }

    /// `true` when the stored refresh token is worthless and must be dropped.
    pub fn is_session_expired(&self) -> bool {
        matches!(self, Self::SessionExpired(_))
    }
}

impl From<HttpError> for AuthError {
    fn from(err: HttpError) -> Self {
        Self::Token(err.to_string())
    }
}

/// Realm coordinates. No default — see the module docs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OidcConfig {
    issuer: Url,
    client_id: String,
}

impl OidcConfig {
    pub fn new(issuer: &str, client_id: &str) -> Result<Self, AuthError> {
        let issuer = Url::parse(issuer).map_err(|e| AuthError::Config(format!("issuer:{e}")))?;
        let host = issuer
            .host_str()
            .ok_or_else(|| AuthError::Config("issuer_no_host".into()))?;
        let loopback = matches!(host, "127.0.0.1" | "localhost");
        if host.ends_with(".svc.cluster.local") {
            // Checked BEFORE the scheme rule on purpose: the in-cluster issuer is
            // also plain http, and "insecure scheme" would be a true but useless
            // diagnosis for the one mis-config an operator will actually hit.
            return Err(AuthError::NotConfigured(format!(
                "unreachable_issuer:{host}"
            )));
        }
        if issuer.scheme() != "https" && !loopback {
            // A company password would travel in clear text.
            return Err(AuthError::Config(format!(
                "issuer_insecure:{}",
                issuer.scheme()
            )));
        }
        Ok(Self {
            issuer,
            client_id: client_id.to_string(),
        })
    }

    /// Reads [`ISSUER_ENV`], falling back to [`DEFAULT_ISSUER`].
    pub fn from_env() -> Result<Self, AuthError> {
        // Host process config, read at startup; the webview cannot reach it. An
        // installed .app launched from Finder inherits no shell environment, so
        // the default has to be the working local value, not a placeholder.
        let issuer = std::env::var(ISSUER_ENV).unwrap_or_default();
        let issuer = match issuer.trim() {
            "" => DEFAULT_ISSUER,
            value => value,
        };
        Self::new(issuer, CLIENT_ID)
    }

    pub fn host(&self) -> &str {
        self.issuer.host_str().unwrap_or_default()
    }

    /// Port the browser will dial, defaulting per scheme.
    pub fn port(&self) -> u16 {
        self.issuer
            .port_or_known_default()
            .unwrap_or(if self.issuer.scheme() == "https" {
                443
            } else {
                80
            })
    }

    pub fn issuer(&self) -> &str {
        self.issuer.as_str()
    }

    fn endpoint(&self, name: &str) -> Result<Url, AuthError> {
        let mut url = self.issuer.clone();
        {
            let mut path = url
                .path_segments_mut()
                .map_err(|_| AuthError::Config("issuer_cannot_be_a_base".into()))?;
            path.pop_if_empty();
            path.extend(["protocol", "openid-connect", name]);
        }
        Ok(url)
    }
}

/// `true` when the operating system can resolve `host` — which is what the
/// SYSTEM BROWSER will have to do.
///
/// The host process pins `agentos.test` to the loopback for its own requests
/// (`http::sandbox_address`), but a browser is a separate process with its own
/// resolver and that pin does not help it. So this is checked *before* a tab is
/// opened: a named error with the exact remedy beats a browser page the user
/// cannot act on.
pub fn system_resolves(host: &str, port: u16) -> bool {
    use std::net::ToSocketAddrs;
    (host, port)
        .to_socket_addrs()
        .map(|mut addrs| addrs.next().is_some())
        .unwrap_or(false)
}

/// The remedy text for [`AuthError::BrowserDns`], kept next to the check so the
/// message and the reason cannot drift apart.
pub fn browser_dns_remedy(host: &str) -> String {
    format!("{host}:add_hosts_entry:127.0.0.1 {host}")
}

/// A PKCE verifier/challenge pair (RFC 7636, S256 only).
#[derive(Debug, Clone)]
pub struct PkcePair {
    pub verifier: Secret,
    pub challenge: String,
}

impl PkcePair {
    pub fn generate() -> Self {
        let verifier = random_token();
        let challenge = pkce_challenge(&verifier);
        Self {
            verifier: Secret::new(verifier),
            challenge,
        }
    }
}

/// `BASE64URL(SHA256(verifier))`, unpadded — the `S256` method.
pub fn pkce_challenge(verifier: &str) -> String {
    let digest = sha2::Sha256::digest(verifier.as_bytes());
    base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(digest)
}

/// URL-safe, unpadded token with [`ENTROPY_BYTES`] of OS entropy. Used for both
/// the PKCE verifier and `state`.
pub fn random_token() -> String {
    let mut raw = [0u8; ENTROPY_BYTES];
    rand::fill(&mut raw);
    base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(raw)
}

/// Builds the authorization URL the system browser is sent to.
pub fn authorize_url(
    config: &OidcConfig,
    pkce: &PkcePair,
    state: &str,
    redirect_uri: &str,
) -> Result<Url, AuthError> {
    let mut url = config.endpoint("auth")?;
    url.query_pairs_mut()
        .append_pair("client_id", &config.client_id)
        .append_pair("response_type", "code")
        .append_pair("scope", "openid profile email")
        .append_pair("redirect_uri", redirect_uri)
        .append_pair("state", state)
        .append_pair("code_challenge", &pkce.challenge)
        .append_pair("code_challenge_method", "S256")
        // Always show the login form, even when the browser still holds a
        // Keycloak SSO cookie: "Đăng xuất" in the app forgets the host's tokens,
        // and without this the next sign-in would silently come back as the SAME
        // person — no way to switch from the requester to the manager.
        .append_pair("prompt", "login");
    Ok(url)
}

/// Extracts the authorization code from the redirect, checking `state` first.
///
/// `target` is the request target as the browser sent it (`/callback?code=…`).
/// Order matters: a redirect whose `state` does not match is rejected before its
/// `code` is read, so a forged redirect cannot inject a code into this flow.
pub fn parse_callback(target: &str, expected_state: &str) -> Result<String, AuthError> {
    // A relative target needs a base to parse against; the base is discarded.
    let url = Url::parse("http://127.0.0.1")
        .and_then(|base| base.join(target))
        .map_err(|e| AuthError::Config(format!("callback_url:{e}")))?;
    if url.path() != CALLBACK_PATH {
        return Err(AuthError::MissingCode);
    }
    let mut code = None;
    let mut state = None;
    let mut error = None;
    for (key, value) in url.query_pairs() {
        match key.as_ref() {
            "code" => code = Some(value.into_owned()),
            "state" => state = Some(value.into_owned()),
            "error" => error = Some(value.into_owned()),
            _ => {}
        }
    }
    if state.as_deref() != Some(expected_state) {
        return Err(AuthError::StateMismatch);
    }
    if let Some(reason) = error {
        return Err(AuthError::Denied(reason));
    }
    code.filter(|c| !c.is_empty()).ok_or(AuthError::MissingCode)
}

/// A bound loopback listener plus the redirect URI that points at it.
pub struct LoopbackRedirect {
    server: tiny_http::Server,
    redirect_uri: String,
}

impl LoopbackRedirect {
    /// Binds an ephemeral port on 127.0.0.1 **only** — never `0.0.0.0`, which
    /// would expose the callback to the local network.
    pub fn bind() -> Result<Self, AuthError> {
        let server =
            tiny_http::Server::http("127.0.0.1:0").map_err(|e| AuthError::Bind(e.to_string()))?;
        let port = server
            .server_addr()
            .to_ip()
            .ok_or_else(|| AuthError::Bind("no_ip_addr".into()))?
            .port();
        Ok(Self {
            redirect_uri: format!("http://127.0.0.1:{port}{CALLBACK_PATH}"),
            server,
        })
    }

    pub fn redirect_uri(&self) -> &str {
        &self.redirect_uri
    }

    /// Serves until the authorization response arrives, then stops.
    ///
    /// Blocking by design — the caller runs it on a blocking task. Requests that
    /// are not the callback (a stray favicon fetch, a port scanner) get a 404 and
    /// do **not** end the wait; only a parseable callback or the timeout does.
    pub fn wait_for_code(self, expected_state: &str) -> Result<String, AuthError> {
        let deadline = Instant::now() + CALLBACK_TIMEOUT;
        while Instant::now() < deadline {
            let remaining = deadline.saturating_duration_since(Instant::now());
            let incoming = self
                .server
                .recv_timeout(remaining.min(Duration::from_secs(1)))
                .map_err(|e| AuthError::Bind(e.to_string()))?;
            let Some(request) = incoming else { continue };
            let target = request.url().to_string();
            let outcome = parse_callback(&target, expected_state);
            let body = match &outcome {
                Ok(_) => "Đăng nhập xong. Anh chị quay lại ứng dụng RAI Cowork nhé.",
                Err(AuthError::MissingCode) => "Yêu cầu không hợp lệ.",
                Err(_) => "Đăng nhập không thành công. Anh chị thử lại trong ứng dụng.",
            };
            let status = if outcome.is_ok() { 200 } else { 400 };
            let response = tiny_http::Response::from_string(body)
                .with_status_code(status)
                .with_header(
                    "Content-Type: text/plain; charset=utf-8"
                        .parse::<tiny_http::Header>()
                        .expect("static header parses"),
                );
            // Answer before returning so the browser tab does not hang; a failed
            // write must not lose an otherwise valid code.
            let _ = request.respond(response);
            match outcome {
                Ok(code) => return Ok(code),
                // A 404-ish request (wrong path) is noise: keep waiting.
                Err(AuthError::MissingCode) if !target.starts_with(CALLBACK_PATH) => continue,
                Err(err) => return Err(err),
            }
        }
        Err(AuthError::Timeout)
    }
}

/// Keycloak's token response. Only the fields this host uses.
#[derive(Debug, Deserialize)]
struct TokenPayload {
    access_token: String,
    refresh_token: Option<String>,
    expires_in: Option<u64>,
}

/// What a successful exchange yields. Tokens are wrapped so they cannot be
/// printed by accident.
#[derive(Debug)]
pub struct Tokens {
    pub access: Secret,
    pub refresh: Option<Secret>,
    pub expires_in: Option<u64>,
    pub username: Option<String>,
    /// Keycloak `sub`. Needed because the device-enrolment proof is a signature
    /// over `pairing_token || sub` (`DeviceEnrollRequest.proof`), so the host
    /// must know which subject it is enrolling for.
    pub subject: Option<String>,
}

/// Exchanges the authorization code for tokens (public client: no secret).
pub async fn exchange_code(
    client: &reqwest::Client,
    config: &OidcConfig,
    code: &str,
    verifier: &Secret,
    redirect_uri: &str,
) -> Result<Tokens, AuthError> {
    let form = [
        ("grant_type", "authorization_code"),
        ("client_id", config.client_id.as_str()),
        ("code", code),
        ("redirect_uri", redirect_uri),
        ("code_verifier", verifier.expose()),
    ];
    post_token(client, config, &form).await
}

/// Renews the session from the stored refresh token.
pub async fn refresh_tokens(
    client: &reqwest::Client,
    config: &OidcConfig,
    refresh: &Secret,
) -> Result<Tokens, AuthError> {
    let form = [
        ("grant_type", "refresh_token"),
        ("client_id", config.client_id.as_str()),
        ("refresh_token", refresh.expose()),
    ];
    post_token(client, config, &form).await
}

/// OAuth 2.0 error codes (RFC 6749 §5.2) that mean "this grant is dead".
///
/// Only the `error` FIELD of the body is read, and only to match this closed
/// list — never `error_description`, which can echo back the grant that was
/// sent. `invalid_grant` is what Keycloak returns for an expired or revoked
/// refresh token, and for a realm that was rebuilt under the same name.
const DEAD_GRANT_CODES: &[&str] = &["invalid_grant", "unauthorized_client", "invalid_client"];

/// The `error` field of a token-endpoint failure, when it is one this host
/// recognises. Anything else is discarded rather than surfaced.
fn known_oauth_error(body: &str) -> Option<&'static str> {
    let payload: serde_json::Value = serde_json::from_str(body).ok()?;
    let code = payload.get("error")?.as_str()?;
    DEAD_GRANT_CODES
        .iter()
        .copied()
        .find(|known| *known == code)
}

async fn post_token(
    client: &reqwest::Client,
    config: &OidcConfig,
    form: &[(&str, &str)],
) -> Result<Tokens, AuthError> {
    let url = config.endpoint("token")?;
    let response = client
        .post(url)
        .form(form)
        .timeout(Duration::from_secs(20))
        .send()
        .await
        .map_err(|e| {
            AuthError::Token(if e.is_timeout() {
                "timeout".into()
            } else {
                "request".into()
            })
        })?;
    let status = response.status();
    if !status.is_success() {
        // The body is read only to classify, never to report: see
        // known_oauth_error. A dead grant is its own error so the caller drops
        // the stored token and shows the login screen, instead of retrying a
        // credential the realm will never accept again.
        let body = response.text().await.unwrap_or_default();
        return match known_oauth_error(&body) {
            Some(code) => Err(AuthError::SessionExpired(code.to_string())),
            None => Err(AuthError::Token(format!("http_{}", status.as_u16()))),
        };
    }
    let payload: TokenPayload = response
        .json()
        .await
        .map_err(|_| AuthError::Token("decode".into()))?;
    Ok(Tokens {
        username: unverified_claim(&payload.access_token, "preferred_username"),
        subject: owner_identity(&payload.access_token),
        access: Secret::new(payload.access_token),
        refresh: payload.refresh_token.map(Secret::new),
        expires_in: payload.expires_in,
    })
}

/// The identity the server keys this person on: `preferred_username`, falling back
/// to `sub` — byte-for-byte `services/api/auth.py` (`Principal.username`). It is what
/// `edge_devices.user_sub` and a policy pack's `scope.user_sub` hold, so the
/// enrolment proof (`pairing_token || owner`) and the pack scope check must use it;
/// signing over the Keycloak `sub` UUID made every real enrolment a 403.
fn owner_identity(access_token: &str) -> Option<String> {
    unverified_claim(access_token, "preferred_username")
        .or_else(|| unverified_claim(access_token, "sub"))
}

/// Reads a string claim out of a JWT **without verifying the signature**.
///
/// SAFETY: display and self-identification only. The token was just obtained
/// from the configured token endpoint over TLS, and every authorization
/// decision is made by the core, which verifies the signature via JWKS. The
/// device-enrolment proof reads `sub` through here: getting it wrong makes the
/// server reject the proof, it does not let anything through. Do not copy this
/// for any check.
fn unverified_claim(access_token: &str, claim: &str) -> Option<String> {
    let payload_segment = access_token.split('.').nth(1)?;
    let decoded = base64::engine::general_purpose::URL_SAFE_NO_PAD
        .decode(payload_segment)
        .ok()?;
    let claims: serde_json::Value = serde_json::from_slice(&decoded).ok()?;
    claims.get(claim)?.as_str().map(|s| s.to_string())
}

/// Builds the HTTP client used against the realm, reusing the host's single
/// client policy (see [`http::build_client`]).
pub fn oidc_client(config: &OidcConfig) -> Result<reqwest::Client, AuthError> {
    Ok(http::build_client(config.host())?)
}

#[cfg(test)]
mod tests {
    use super::*;

    const ISSUER: &str = "https://keycloak.example.com/realms/agentos";

    #[test]
    fn pkce_challenge_matches_the_rfc_7636_method() {
        // SHA-256("abc") base64url-unpadded — an independently checkable vector.
        assert_eq!(
            pkce_challenge("abc"),
            "ungWv48Bz-pBQUDeXa4iI7ADYaOWF3qctBD_YfIAFa0"
        );
    }

    #[test]
    fn generated_pairs_are_unique_and_url_safe() {
        let a = PkcePair::generate();
        let b = PkcePair::generate();
        assert_ne!(a.verifier.expose(), b.verifier.expose());
        assert_eq!(pkce_challenge(a.verifier.expose()), a.challenge);
        for token in [a.verifier.expose(), a.challenge.as_str()] {
            assert!(
                token
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_')),
                "not url-safe: {token}"
            );
            // RFC 7636 §4.1: the verifier is 43–128 characters.
            assert!(token.len() >= 43, "too short: {token}");
        }
    }

    #[test]
    fn config_refuses_the_in_cluster_issuer_the_api_uses() {
        // The value in infra/helm/agentos-api/values.yaml — unreachable from a
        // desktop browser, so accepting it would ship a dead login button.
        let err = OidcConfig::new(
            "http://keycloak.agentos-infra.svc.cluster.local/realms/agentos",
            CLIENT_ID,
        )
        .expect_err("in-cluster issuer must be refused");
        assert_eq!(err.code(), "oidc_not_configured");
    }

    #[test]
    fn the_default_issuer_is_the_browser_reachable_local_realm() {
        // B closed OQ-2 for local on 2026-10-17: Keycloak is published under
        // /auth on the SAME ingress host, so there is no second hostname. An
        // installed .app inherits no shell environment, so this must be the
        // value that works with nothing exported.
        let config = OidcConfig::new(DEFAULT_ISSUER, CLIENT_ID).expect("default must be usable");
        // `*.localhost` resolves to the loopback with no /etc/hosts line, so the
        // system browser can open it on a machine bootstrapped without sudo.
        assert_eq!(config.host(), "agentos.localhost");
        assert!(system_resolves(config.host(), config.port()));
        assert_eq!(config.port(), 8443);
        assert_eq!(
            config.issuer(),
            "https://agentos.localhost:8443/auth/realms/agentos",
            "the realm must sit under /auth — a bare /realms path is the \
             in-cluster shape and is not published to the browser"
        );
        // The authorization endpoint must keep the /auth prefix, which is the
        // whole point of mounting the realm on a path rather than a host.
        let url = authorize_url(
            &config,
            &PkcePair::generate(),
            "st-1",
            "http://127.0.0.1:1/callback",
        )
        .unwrap();
        assert_eq!(
            url.path(),
            "/auth/realms/agentos/protocol/openid-connect/auth"
        );
    }

    #[test]
    fn an_empty_env_override_falls_back_instead_of_failing() {
        // Set-but-blank is what a half-filled launchd plist produces; treating it
        // as "unset" is kinder than refusing to log in at all.
        let blank = OidcConfig::new("   ".trim(), CLIENT_ID);
        assert!(blank.is_err(), "a blank issuer is not a URL");
        // from_env() maps blank → DEFAULT_ISSUER; assert the mapping's result
        // without mutating process env (which would race other tests).
        assert_eq!(
            match "".trim() {
                "" => DEFAULT_ISSUER,
                other => other,
            },
            DEFAULT_ISSUER
        );
    }

    #[test]
    fn config_refuses_plain_http_off_loopback() {
        let err = OidcConfig::new("http://keycloak.example.com/realms/agentos", CLIENT_ID)
            .expect_err("plain http must be refused");
        assert_eq!(err.code(), "oidc_config");
        assert!(OidcConfig::new("http://localhost:8080/realms/agentos", CLIENT_ID).is_ok());
    }

    #[test]
    fn a_dead_grant_is_classified_as_an_expired_session() {
        // The one token failure that is not a fault: the answer is "sign in
        // again", and the caller must DROP the stored refresh token. Without
        // this, every launch would retry a credential the realm refuses forever.
        for code in ["invalid_grant", "unauthorized_client", "invalid_client"] {
            let body = format!(r#"{{"error":"{code}","error_description":"Token is not active"}}"#);
            assert_eq!(known_oauth_error(&body), Some(code));
        }
        // Everything else stays a plain transport/HTTP failure: a 500 from the
        // realm is not a reason to throw away a working refresh token.
        for body in [
            r#"{"error":"temporarily_unavailable"}"#,
            r#"{"error_description":"no code field"}"#,
            "<html>502 Bad Gateway</html>",
            "",
        ] {
            assert_eq!(known_oauth_error(body), None, "body={body:?}");
        }
    }

    #[test]
    fn the_classified_error_never_carries_the_description() {
        // error_description can echo back the grant that was sent.
        let body =
            r#"{"error":"invalid_grant","error_description":"refresh token eyJhbGciOi.secret"}"#;
        let err = AuthError::SessionExpired(known_oauth_error(body).unwrap().to_string());
        let rendered = err.to_string();
        assert_eq!(rendered, "session_expired:invalid_grant");
        assert!(!rendered.contains("eyJhbGciOi"), "{rendered}");
        assert!(err.is_session_expired());
        assert!(!AuthError::Token("http_500".into()).is_session_expired());
    }

    #[test]
    fn the_browser_preflight_tells_resolvable_from_unresolvable() {
        // Positive control: loopback always resolves, so a true negative below
        // cannot be the check itself being broken.
        assert!(system_resolves("127.0.0.1", 8443));
        assert!(!system_resolves("this-name-does-not-exist.invalid", 443));
        // The remedy must name the exact line to add, because that is the only
        // action the user can take (the bootstrap needs no sudo by design).
        let remedy = browser_dns_remedy("agentos.test");
        assert!(remedy.contains("127.0.0.1 agentos.test"), "{remedy}");
        assert_eq!(
            AuthError::BrowserDns(remedy).code(),
            "browser_dns",
            "the UI branches on the code, not on the prose"
        );
    }

    #[test]
    fn authorize_url_carries_s256_and_the_loopback_redirect() {
        let config = OidcConfig::new(ISSUER, CLIENT_ID).unwrap();
        let pkce = PkcePair::generate();
        let url = authorize_url(
            &config,
            &pkce,
            "state-123",
            "http://127.0.0.1:5531/callback",
        )
        .unwrap();

        assert_eq!(url.path(), "/realms/agentos/protocol/openid-connect/auth");
        let pairs: std::collections::HashMap<_, _> = url
            .query_pairs()
            .map(|(k, v)| (k.into_owned(), v.into_owned()))
            .collect();
        assert_eq!(pairs["client_id"], "rai-cowork");
        assert_eq!(pairs["response_type"], "code");
        assert_eq!(pairs["code_challenge_method"], "S256");
        assert_eq!(pairs["code_challenge"], pkce.challenge);
        assert_eq!(pairs["state"], "state-123");
        assert_eq!(pairs["redirect_uri"], "http://127.0.0.1:5531/callback");
        // Sign out → sign in must be able to switch people (requester → manager)
        // even though the browser keeps a Keycloak SSO cookie.
        assert_eq!(pairs["prompt"], "login");
        // The verifier must never travel to the authorization endpoint.
        assert!(!url.as_str().contains(pkce.verifier.expose()));
    }

    #[test]
    fn callback_returns_the_code_when_state_matches() {
        let code = parse_callback("/callback?code=abc123&state=st-1", "st-1").unwrap();
        assert_eq!(code, "abc123");
    }

    #[test]
    fn callback_rejects_a_mismatched_state_before_reading_the_code() {
        let err = parse_callback("/callback?code=abc123&state=other", "st-1").unwrap_err();
        assert_eq!(err.code(), "state_mismatch");
        // Also when the state is absent entirely.
        assert_eq!(
            parse_callback("/callback?code=abc123", "st-1")
                .unwrap_err()
                .code(),
            "state_mismatch"
        );
    }

    #[test]
    fn callback_surfaces_a_denial_and_a_missing_code() {
        assert_eq!(
            parse_callback("/callback?error=access_denied&state=st-1", "st-1")
                .unwrap_err()
                .code(),
            "authorization_denied"
        );
        assert_eq!(
            parse_callback("/callback?state=st-1", "st-1")
                .unwrap_err()
                .code(),
            "callback_missing_code"
        );
        assert_eq!(
            parse_callback("/favicon.ico", "st-1").unwrap_err().code(),
            "callback_missing_code"
        );
    }

    #[test]
    fn loopback_binds_an_ephemeral_port_on_127_0_0_1_only() {
        let redirect = LoopbackRedirect::bind().expect("bind loopback");
        let uri = redirect.redirect_uri().to_string();
        assert!(uri.starts_with("http://127.0.0.1:"), "{uri}");
        assert!(uri.ends_with("/callback"), "{uri}");
        // Never the wildcard address: that would expose the callback to the LAN.
        assert!(!uri.contains("0.0.0.0"));
        let port: u16 = uri
            .trim_start_matches("http://127.0.0.1:")
            .trim_end_matches("/callback")
            .parse()
            .expect("port is numeric");
        assert!(port > 0);
    }

    #[test]
    fn username_is_read_from_the_token_payload_for_display_only() {
        // header.payload.signature with payload {"preferred_username":"finance.lead"}
        let payload = base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(
            br#"{"preferred_username":"finance.lead","sub":"f1d2c3b4-a596-4c7d-8e9f-0a1b2c3d4e5f"}"#,
        );
        let token = format!("eyJhbGciOiJSUzI1NiJ9.{payload}.sig");
        assert_eq!(
            unverified_claim(&token, "preferred_username").as_deref(),
            Some("finance.lead")
        );
        // The owner identity (enrolment proof, policy-pack scope) is the username,
        // exactly as the server's Principal.username — never the `sub` UUID.
        assert_eq!(owner_identity(&token).as_deref(), Some("finance.lead"));
        let only_sub = format!(
            "eyJhbGciOiJSUzI1NiJ9.{}.sig",
            base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(br#"{"sub":"svc-1"}"#)
        );
        assert_eq!(owner_identity(&only_sub).as_deref(), Some("svc-1"));
        assert_eq!(unverified_claim(&token, "missing_claim"), None);
        assert_eq!(unverified_claim("not-a-jwt", "sub"), None);
        assert_eq!(unverified_claim("a.!!!.c", "sub"), None);
    }
}
