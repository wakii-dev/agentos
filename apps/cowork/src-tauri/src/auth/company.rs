//! Does the company sign-in behind this session still work? (#3301)
//!
//! Calls to company systems go out with the token Keycloak stored when the person signed
//! in through the company IdP. It lives some hours, has no refresh, and dies on its own
//! while this app's session goes on. The gateway reads it exactly like this
//! (`GET {issuer}/broker/{alias}/token` with the person's bearer) and refuses the call
//! once it has expired; asking first lets the person sign in BEFORE the work starts.
//!
//! Only the expiry is read. The company token is dropped here: never stored, logged,
//! or sent to the webview. Anything unclear is [`CompanySignIn::Unknown`], which asks
//! the person nothing: a run that meets a dead sign-in still stops and waits (#3310).

use std::time::Duration;

use serde::Serialize;
use url::Url;

use super::{AuthError, OidcConfig, unverified_claims};

/// Asked for this much before the end, so the work that starts now can finish.
const MARGIN_S: u64 = 15 * 60;

/// A person waits behind this question, so it gives up early.
const TIMEOUT: Duration = Duration::from_secs(5);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CompanySignIn {
    Usable,
    /// Signing in again is what brings a usable one.
    SignInAgain,
    Unknown,
}

fn token_url(config: &OidcConfig, alias: &str) -> Result<Url, AuthError> {
    let mut url = config.issuer.clone();
    url.path_segments_mut()
        .map_err(|_| AuthError::Config("issuer_cannot_be_a_base".into()))?
        .pop_if_empty()
        .extend(["broker", alias, "token"]);
    Ok(url)
}

/// The stored token, whichever way the IdP answered: JSON, or a form (as the gateway).
fn access_token(body: &str) -> Option<String> {
    match serde_json::from_str::<serde_json::Value>(body) {
        Ok(json) => json.get("access_token")?.as_str().map(str::to_string),
        Err(_) => url::form_urlencoded::parse(body.as_bytes())
            .find(|(key, _)| key == "access_token")
            .map(|(_, value)| value.into_owned()),
    }
}

fn judge(status: u16, body: &str, now: u64) -> CompanySignIn {
    match status {
        200 => {}
        // Not linked, or its session is gone: the gateway asks for a new sign-in too.
        400 => return CompanySignIn::SignInAgain,
        _ => return CompanySignIn::Unknown,
    }
    let Some(token) = access_token(body) else {
        return CompanySignIn::SignInAgain;
    };
    let exp = unverified_claims(&token).and_then(|claims| claims.get("exp")?.as_u64());
    match exp {
        Some(exp) if exp <= now + MARGIN_S => CompanySignIn::SignInAgain,
        Some(_) => CompanySignIn::Usable,
        None => CompanySignIn::Unknown,
    }
}

/// Asks the realm about the sign-in through `alias`, at `now` (epoch seconds).
pub async fn company_sign_in(
    client: &reqwest::Client,
    config: &OidcConfig,
    alias: &str,
    bearer: &str,
    now: u64,
) -> Result<CompanySignIn, AuthError> {
    let response = client
        .get(token_url(config, alias)?)
        .bearer_auth(bearer)
        .header("accept", "application/json")
        .timeout(TIMEOUT)
        .send()
        .await
        .map_err(|_| AuthError::Token("broker_request".into()))?;
    let status = response.status().as_u16();
    let body = response
        .text()
        .await
        .map_err(|_| AuthError::Token("broker_body".into()))?;
    Ok(judge(status, &body, now))
}

#[cfg(test)]
mod tests {
    use super::*;
    use base64::Engine as _;

    const NOW: u64 = 1_800_000_000;

    fn jwt(claims: &str) -> String {
        let body = base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(claims);
        format!("h.{body}.s")
    }

    fn stored(claims: &str) -> String {
        serde_json::json!({ "access_token": jwt(claims) }).to_string()
    }

    #[test]
    fn a_stored_token_is_usable_only_with_time_left_to_work() {
        let at = |exp: u64| judge(200, &stored(&format!(r#"{{"exp":{exp}}}"#)), NOW);
        assert_eq!(at(NOW + MARGIN_S + 1), CompanySignIn::Usable);
        assert_eq!(at(NOW + MARGIN_S), CompanySignIn::SignInAgain);
        assert_eq!(at(NOW - 1), CompanySignIn::SignInAgain);
        let form = format!("access_token={}&x=1", jwt(r#"{"exp":1}"#));
        assert_eq!(judge(200, &form, NOW), CompanySignIn::SignInAgain);
    }

    #[test]
    fn only_an_answer_that_a_sign_in_fixes_asks_for_one() {
        assert_eq!(judge(400, "{}", NOW), CompanySignIn::SignInAgain);
        assert_eq!(judge(200, "{}", NOW), CompanySignIn::SignInAgain);
        for status in [401, 403, 404, 500, 503] {
            assert_eq!(judge(status, "{}", NOW), CompanySignIn::Unknown, "{status}");
        }
        assert_eq!(judge(200, &stored("{}"), NOW), CompanySignIn::Unknown);
        let opaque = r#"{"access_token":"opaque"}"#;
        assert_eq!(judge(200, opaque, NOW), CompanySignIn::Unknown);
    }

    #[test]
    fn the_question_goes_to_the_realms_broker() {
        let config = OidcConfig::new("https://kc.example.com/realms/r/", "rai-cowork").unwrap();
        assert_eq!(
            token_url(&config, "a/b").unwrap().as_str(),
            "https://kc.example.com/realms/r/broker/a%2Fb/token"
        );
    }

    #[tokio::test]
    async fn the_question_carries_the_persons_bearer_and_a_refused_call_is_unknown() {
        let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
        let issuer = format!("http://{}/realms/r", server.server_addr().to_ip().unwrap());
        let seen = std::thread::spawn(move || {
            let request = server.recv().unwrap();
            let bearer = request
                .headers()
                .iter()
                .find(|h| h.field.equiv("Authorization"))
                .map(|h| h.value.to_string());
            let path = request.url().to_string();
            let reply = tiny_http::Response::from_string("{}").with_status_code(403);
            request.respond(reply).unwrap();
            (path, bearer)
        });
        let config = OidcConfig::new(&issuer, "rai-cowork").unwrap();
        let client = reqwest::Client::new();
        let found = company_sign_in(&client, &config, "idp-a", "access-1", NOW).await;
        assert_eq!(found, Ok(CompanySignIn::Unknown));
        assert_eq!(
            seen.join().unwrap(),
            (
                "/realms/r/broker/idp-a/token".into(),
                Some("Bearer access-1".into())
            )
        );
    }
}
