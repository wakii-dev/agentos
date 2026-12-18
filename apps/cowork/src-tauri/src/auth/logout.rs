//! RP-initiated logout (OIDC RP-Initiated Logout 1.0): ends the Keycloak SSO
//! session the SYSTEM BROWSER holds, not just the host's tokens (GitLab #2804).
//!
//! Without it, "Đăng xuất" forgot the host's tokens but left the browser's
//! Keycloak cookie, so signing in as someone else ended on Keycloak's "You are
//! already authenticated as different user … Please sign out first." The URL is
//! the realm's `end_session_endpoint` (`{issuer}/protocol/openid-connect/logout`,
//! built like every other endpoint) with `client_id` and, when this run still
//! holds one, `id_token_hint`.
//!
//! **Coming back (#3374).** With a loopback listener bound, the URL also carries
//! `post_logout_redirect_uri` (`http://127.0.0.1:<port>/signed-out`, registered on the
//! client without a port like the login redirect) and a `state`. Keycloak sends the
//! browser there only once the whole logout is over, the company IdP's leg included;
//! until then this app must not end the same session on the realm.

use std::time::Duration;

use url::Url;

use super::{AuthError, OidcConfig};
use crate::keychain::Secret;

/// Where Keycloak sends the browser back once the logout is over.
pub(super) const SIGNED_OUT_PATH: &str = "/signed-out";

/// The logout URL to open in the system browser. `id_token_hint` lets Keycloak
/// end the session without asking; without it Keycloak asks for confirmation.
/// `back` is `(post_logout_redirect_uri, state)` when a listener waits for the browser.
pub fn logout_url(
    config: &OidcConfig,
    id_token_hint: Option<&Secret>,
    back: Option<(&str, &str)>,
) -> Result<Url, AuthError> {
    let mut url = config.endpoint("logout")?;
    {
        let mut query = url.query_pairs_mut();
        query.append_pair("client_id", &config.client_id);
        if let Some(hint) = id_token_hint.filter(|hint| !hint.is_empty()) {
            query.append_pair("id_token_hint", hint.expose());
        }
        if let Some((redirect_uri, state)) = back {
            query.append_pair("post_logout_redirect_uri", redirect_uri);
            query.append_pair("state", state);
        }
    }
    Ok(url)
}

/// `true` when `target` (`/signed-out?state=…`, as the browser sent it) is Keycloak
/// sending back the logout this app started: the path and the `state` both match.
pub(super) fn is_signed_out(target: &str, expected_state: &str) -> bool {
    let Ok(url) = Url::parse("http://127.0.0.1").and_then(|base| base.join(target)) else {
        return false;
    };
    url.path() == SIGNED_OUT_PATH
        && url
            .query_pairs()
            .any(|(key, value)| key == "state" && value == expected_state)
}

/// Ends this app's OWN session on the realm (#3301). The browser logout above does not:
/// an offline session outlives it, so a forgotten token would stay usable for weeks.
/// An answer that the session is gone already (400) is success.
pub async fn end_session(
    client: &reqwest::Client,
    config: &OidcConfig,
    refresh: &Secret,
) -> Result<(), AuthError> {
    let form = [
        ("client_id", config.client_id.as_str()),
        ("refresh_token", refresh.expose()),
    ];
    let response = client
        .post(config.endpoint("logout")?)
        .form(&form)
        .timeout(Duration::from_secs(5))
        .send()
        .await
        .map_err(|_| AuthError::Token("logout_request".into()))?;
    let status = response.status();
    if status.is_success() || status.as_u16() == 400 {
        Ok(())
    } else {
        Err(AuthError::Token(format!("logout_http_{}", status.as_u16())))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    use crate::auth::{CLIENT_ID, Tokens};
    use crate::keychain::Session;

    fn config() -> OidcConfig {
        OidcConfig::new("https://kc.example.com/realms/ain-dev", CLIENT_ID).unwrap()
    }

    fn pairs(url: &Url) -> Vec<(String, String)> {
        url.query_pairs().into_owned().collect()
    }

    #[test]
    fn the_logout_url_is_the_realms_end_session_endpoint_with_the_hint() {
        let hint = Secret::new("id-token-value");
        let url = logout_url(&config(), Some(&hint), None).unwrap();
        assert_eq!(url.scheme(), "https");
        assert_eq!(url.host_str(), Some("kc.example.com"));
        assert_eq!(url.path(), "/realms/ain-dev/protocol/openid-connect/logout");
        assert_eq!(
            pairs(&url),
            vec![
                ("client_id".into(), CLIENT_ID.into()),
                ("id_token_hint".into(), "id-token-value".into()),
            ]
        );
        // No way back unless a listener waits for it.
        assert!(!url.as_str().contains("post_logout_redirect_uri"));
    }

    #[test]
    fn a_waiting_listener_gets_the_browser_back_with_its_state() {
        let back = Some(("http://127.0.0.1:5123/signed-out", "st-9"));
        let url = logout_url(&config(), None, back).unwrap();
        assert_eq!(
            pairs(&url),
            vec![
                ("client_id".into(), CLIENT_ID.into()),
                (
                    "post_logout_redirect_uri".into(),
                    "http://127.0.0.1:5123/signed-out".into()
                ),
                ("state".into(), "st-9".into()),
            ]
        );
    }

    #[test]
    fn only_the_signed_out_path_with_its_own_state_counts_as_back() {
        assert!(is_signed_out("/signed-out?state=st-9", "st-9"));
        assert!(!is_signed_out("/signed-out?state=other", "st-9"));
        assert!(!is_signed_out("/signed-out", "st-9"));
        assert!(!is_signed_out("/callback?state=st-9", "st-9"));
        assert!(!is_signed_out("/favicon.ico", "st-9"));
    }

    #[test]
    fn without_an_id_token_the_logout_url_names_only_the_client() {
        for hint in [None, Some(Secret::new(""))] {
            let url = logout_url(&config(), hint.as_ref(), None).unwrap();
            assert_eq!(pairs(&url), vec![("client_id".into(), CLIENT_ID.into())]);
        }
        // A trailing slash on the issuer does not double the path separator.
        let slash = OidcConfig::new("https://kc.example.com/realms/ain-dev/", CLIENT_ID).unwrap();
        assert_eq!(
            logout_url(&slash, None, None).unwrap().path(),
            "/realms/ain-dev/protocol/openid-connect/logout"
        );
    }

    #[test]
    fn the_id_token_never_shows_in_debug_output() {
        let tokens = Tokens {
            access: Secret::new("access-value"),
            refresh: None,
            expires_in: Some(300),
            username: None,
            subject: None,
            id_token: Some(Secret::new("id-token-value")),
        };
        assert!(!format!("{tokens:?}").contains("id-token-value"));
        let mut session = Session::default();
        session.adopt(tokens);
        assert!(!format!("{session:?}").contains("id-token-value"));
        // Memory only, handed out once, and gone after a sign-out.
        assert_eq!(
            session.take_id_token().map(|s| s.expose().to_string()),
            Some("id-token-value".into())
        );
        assert!(session.take_id_token().is_none());
    }

    #[test]
    fn a_renewal_without_an_id_token_keeps_the_known_one_and_clear_drops_it() {
        let tokens = |id: Option<&str>| Tokens {
            access: Secret::new("a"),
            refresh: None,
            expires_in: Some(300),
            username: None,
            subject: None,
            id_token: id.map(Secret::new),
        };
        let mut session = Session::default();
        session.adopt(tokens(Some("id-1")));
        session.adopt(tokens(None));
        session.adopt(tokens(Some("id-2")));
        session.adopt(tokens(None));
        assert_eq!(session.take_id_token(), Some(Secret::new("id-2")));
        session.adopt(tokens(Some("id-3")));
        session.clear();
        assert!(session.take_id_token().is_none());
    }

    #[tokio::test]
    async fn ending_the_own_session_posts_its_token_and_a_gone_one_counts_as_ended() {
        for (status, ended) in [(204, true), (400, true), (503, false)] {
            let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
            let issuer = format!("http://{}/realms/r", server.server_addr().to_ip().unwrap());
            let seen = std::thread::spawn(move || {
                let mut request = server.recv().unwrap();
                let mut body = String::new();
                request.as_reader().read_to_string(&mut body).unwrap();
                let sent = format!("{} {} {body}", request.method(), request.url());
                let reply = tiny_http::Response::from_string("{}").with_status_code(status);
                request.respond(reply).unwrap();
                sent
            });
            let config = OidcConfig::new(&issuer, CLIENT_ID).unwrap();
            let client = reqwest::Client::new();
            let outcome = end_session(&client, &config, &Secret::new("r-1")).await;
            assert_eq!(outcome.is_ok(), ended, "{status}");
            assert_eq!(
                seen.join().unwrap(),
                "POST /realms/r/protocol/openid-connect/logout client_id=rai-cowork&refresh_token=r-1"
            );
        }
    }
}
