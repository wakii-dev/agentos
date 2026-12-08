//! RP-initiated logout (OIDC RP-Initiated Logout 1.0): ends the Keycloak SSO
//! session the SYSTEM BROWSER holds, not just the host's tokens (GitLab #2804).
//!
//! Without it, "Đăng xuất" forgot the host's tokens but left the browser's
//! Keycloak cookie, so signing in as someone else ended on Keycloak's "You are
//! already authenticated as different user … Please sign out first." The URL is
//! the realm's `end_session_endpoint` (`{issuer}/protocol/openid-connect/logout`,
//! built like every other endpoint) with `client_id` and, when this run still
//! holds one, `id_token_hint`. No `post_logout_redirect_uri`: the client has none
//! registered, so Keycloak shows its own "logged out" page.

use url::Url;

use super::{AuthError, OidcConfig};
use crate::keychain::Secret;

/// The logout URL to open in the system browser. `id_token_hint` lets Keycloak
/// end the session without asking; without it Keycloak asks for confirmation.
pub fn logout_url(config: &OidcConfig, id_token_hint: Option<&Secret>) -> Result<Url, AuthError> {
    let mut url = config.endpoint("logout")?;
    {
        let mut query = url.query_pairs_mut();
        query.append_pair("client_id", &config.client_id);
        if let Some(hint) = id_token_hint.filter(|hint| !hint.is_empty()) {
            query.append_pair("id_token_hint", hint.expose());
        }
    }
    Ok(url)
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
        let url = logout_url(&config(), Some(&hint)).unwrap();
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
        // No redirect the client has not registered.
        assert!(!url.as_str().contains("post_logout_redirect_uri"));
    }

    #[test]
    fn without_an_id_token_the_logout_url_names_only_the_client() {
        for hint in [None, Some(Secret::new(""))] {
            let url = logout_url(&config(), hint.as_ref()).unwrap();
            assert_eq!(pairs(&url), vec![("client_id".into(), CLIENT_ID.into())]);
        }
        // A trailing slash on the issuer does not double the path separator.
        let slash = OidcConfig::new("https://kc.example.com/realms/ain-dev/", CLIENT_ID).unwrap();
        assert_eq!(
            logout_url(&slash, None).unwrap().path(),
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
}
