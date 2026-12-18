//! The app's own session: its time limit, its one keychain entry, and the races around it.

use base64::Engine as _;

use super::*;
use crate::auth::AuthError;
use crate::http;
use crate::keychain::MemoryTokenStore;

const NOW: u64 = 1_800_000_000;
const TEN_HOURS: u64 = 10 * 60 * 60;

fn host() -> HostState {
    let config = http::HostConfig::new("https://agentos.test:8443/api").unwrap();
    HostState::new(
        http::CoreClient::new(config).unwrap(),
        Box::new(MemoryTokenStore::default()),
    )
}

fn tokens(refresh: &str, subject: &str) -> Tokens {
    Tokens {
        access: Secret::new("access"),
        refresh: Some(Secret::new(refresh)),
        expires_in: Some(86_400),
        username: None,
        subject: Some(subject.into()),
        id_token: None,
    }
}

fn of_session(sid: &str, tail: &str) -> SignIn {
    let claims = format!(r#"{{"sid":"{sid}"}}"#);
    let body = base64::engine::general_purpose::URL_SAFE_NO_PAD.encode(claims);
    SignIn {
        refresh: Secret::new(format!("h.{body}.{tail}")),
        at: NOW,
    }
}

#[test]
fn a_sign_in_lasts_ten_hours_and_a_future_one_is_not_believed() {
    let sign_in = of_session("s", "a");
    assert_eq!(sign_in.left_s(NOW), TEN_HOURS);
    assert!(!sign_in.is_over(NOW + TEN_HOURS - 61));
    assert!(sign_in.is_over(NOW + TEN_HOURS - 60));
    assert!(sign_in.is_over(NOW + 40 * TEN_HOURS));
    assert!(!sign_in.is_over(NOW - CLOCK_SLACK_S));
    assert!(sign_in.is_over(NOW - CLOCK_SLACK_S - 1));
}

#[test]
fn the_keychain_entry_carries_the_time_and_an_older_builds_entry_is_refused() {
    let sign_in = of_session("s", "a");
    assert_eq!(SignIn::decode(&sign_in.encode()), Some(sign_in.clone()));
    assert_eq!(SignIn::decode(&sign_in.refresh), None);
    for bad in ["", "123", "123.", ".x"] {
        assert_eq!(SignIn::decode(&Secret::new(bad)), None, "{bad}");
    }
    // Measured on the CI realm: 709 characters. Windows refuses more than 1 280.
    let real = SignIn {
        refresh: Secret::new("x".repeat(709)),
        at: NOW,
    };
    assert!(crate::keychain::fits_credential_manager(real.encode().expose()).is_ok());
}

#[tokio::test]
async fn an_older_builds_entry_asks_for_a_sign_in_once_and_is_gone() {
    let host = host();
    host.tokens()
        .save_refresh(&Secret::new("h.browser-session.s"))
        .unwrap();
    assert!(!host.restore().await.unwrap().authenticated);
    assert_eq!(host.tokens().load_refresh().unwrap(), None);
    let why = AuthError::SessionExpired(OLDER_BUILD.into());
    assert_eq!(host.take_ended(), Some(why));
}

#[test]
fn the_access_token_never_outlives_the_sign_in() {
    let host = host();
    let status = host.adopt(tokens("r1", "a")).unwrap();
    assert!(status.expires_in_s.unwrap() <= TEN_HOURS);
    // Renewed nine hours and a half in: what is left is half an hour, not a day.
    let mut current = host.current_sign_in().unwrap();
    current.at -= 9 * 3600 + 1800;
    *host.refresh_cache.lock().unwrap() = Some(current.clone());
    let status = host
        .keep(tokens("r2", "a"), current.at, Some(&current))
        .unwrap();
    assert!(status.expires_in_s.unwrap() <= 1800);
    assert_eq!(host.current_sign_in().unwrap().at, current.at);
}

/// What the realm was asked while `work` ran against it: `(status, bodies)`.
async fn realm(status: u16, hits: usize, host: &HostState) -> Vec<String> {
    realm_with(status, hits, host, false).await
}

/// The same for the pass made when the app quits.
async fn realm_at_exit(host: &HostState) -> Vec<String> {
    realm_with(204, 1, host, true).await
}

async fn realm_with(status: u16, hits: usize, host: &HostState, at_exit: bool) -> Vec<String> {
    let server = tiny_http::Server::http("127.0.0.1:0").unwrap();
    let issuer = format!("http://{}/realms/r", server.server_addr().to_ip().unwrap());
    let seen = std::thread::spawn(move || {
        let mut bodies = Vec::new();
        // Long for a request that must come, short for one that must not.
        let wait = |got: usize| Duration::from_millis(if got < hits { 10_000 } else { 300 });
        while let Ok(Some(mut request)) = server.recv_timeout(wait(bodies.len())) {
            let mut body = String::new();
            request.as_reader().read_to_string(&mut body).unwrap();
            bodies.push(body);
            let reply = tiny_http::Response::from_string("").with_status_code(status);
            request.respond(reply).unwrap();
        }
        bodies
    });
    let config = auth::OidcConfig::new(&issuer, "rai-cowork").unwrap();
    if at_exit {
        host.end_old_sessions_at_exit(&config).await;
    } else {
        host.end_old_sessions(&config).await;
    }
    let bodies = seen.join().unwrap();
    assert_eq!(bodies.len(), hits, "{bodies:?}");
    bodies
}

fn adopt(host: &HostState, sign_in: &SignIn) {
    host.adopt(tokens(sign_in.refresh.expose(), "a")).unwrap();
}

#[tokio::test]
async fn a_sign_out_ends_the_session_on_the_realm_and_tries_again_after_a_failure() {
    let host = host();
    adopt(&host, &of_session("one", "a"));
    realm(204, 0, &host).await; // in use: nothing to end
    host.sign_out().unwrap();
    realm(503, 1, &host).await;
    let sent = realm(204, 1, &host).await;
    assert!(sent[0].contains(of_session("one", "a").refresh.expose()));
    realm(204, 0, &host).await;
}

#[tokio::test]
async fn signing_in_again_ends_the_old_session_unless_it_goes_on() {
    let host = host();
    adopt(&host, &of_session("one", "a"));
    adopt(&host, &of_session("one", "b"));
    realm(204, 0, &host).await; // the same session: ending it would end the new sign-in
    adopt(&host, &of_session("two", "c"));
    let sent = realm(204, 1, &host).await;
    assert!(sent[0].contains(of_session("one", "b").refresh.expose()));
}

#[tokio::test]
async fn a_sign_in_the_keychain_refuses_is_not_left_usable_on_the_realm() {
    struct Full;
    impl crate::keychain::TokenStore for Full {
        fn save_refresh(&self, _: &Secret) -> Result<(), crate::keychain::KeychainError> {
            Err(crate::keychain::KeychainError::Write("full".into()))
        }
        fn load_refresh(&self) -> Result<Option<Secret>, crate::keychain::KeychainError> {
            Ok(None)
        }
        fn clear(&self) -> Result<(), crate::keychain::KeychainError> {
            Ok(())
        }
    }
    let mut host = host();
    host.tokens = Box::new(Full);
    assert!(host.adopt(tokens("unsaved", "a")).is_err());
    let sent = realm(204, 1, &host).await;
    assert!(sent[0].contains("refresh_token=unsaved"));
}

#[tokio::test]
async fn nothing_is_ended_while_the_person_is_at_the_login_page() {
    let host = host();
    adopt(&host, &of_session("one", "a"));
    host.sign_out().unwrap();
    {
        let _at_the_page = host.signing_in();
        realm(204, 0, &host).await;
    }
    realm(204, 1, &host).await;
    // A login that was cancelled while its tokens were on the way leaves none behind.
    host.discard(tokens("late", "a"));
    let sent = realm(204, 1, &host).await;
    assert!(sent[0].contains("refresh_token=late"));
}

#[tokio::test]
async fn nothing_is_ended_until_the_browser_is_back_from_the_logout() {
    // #3374: the realm's logout page leaves for the company IdP and comes back for this very
    // session; ending it meanwhile shows the person Keycloak's error page.
    let host = host();
    adopt(&host, &of_session("one", "a"));
    let (signed_out, browser_busy) = host.sign_out_held();
    signed_out.unwrap();
    assert!(!host.status().authenticated);
    realm(204, 0, &host).await; // a keeper tick while the browser is away
    // The hold is owned: the task that waits for the browser gives it back.
    tokio::spawn(async move { drop(browser_busy) })
        .await
        .unwrap();
    let sent = realm(204, 1, &host).await;
    assert!(sent[0].contains(of_session("one", "a").refresh.expose()));
}

#[tokio::test]
async fn quitting_while_the_browser_logs_out_still_ends_the_session() {
    let host = host();
    adopt(&host, &of_session("one", "a"));
    let (signed_out, _browser_busy) = host.sign_out_held();
    signed_out.unwrap();
    let sent = realm_at_exit(&host).await;
    assert!(sent[0].contains(of_session("one", "a").refresh.expose()));
    realm(204, 0, &host).await; // nothing left for later
}

#[tokio::test]
async fn a_clock_set_back_does_not_stretch_the_limit() {
    let host = host();
    host.adopt(tokens("r1", "a")).unwrap();
    assert!(host.bearer().await.is_ok());
    assert!(!host.needs_renewal());
    // Signed in while the clock was a day ahead; the session still believes it is live.
    let mut ahead = host.current_sign_in().unwrap();
    ahead.at += 86_400;
    *host.refresh_cache.lock().unwrap() = Some(ahead);
    assert!(host.status().authenticated);
    assert!(host.needs_renewal());
    assert!(host.bearer().await.is_err());
}

#[test]
fn another_person_does_not_get_the_files_the_last_one_offered() {
    let host = host();
    let path = std::env::temp_dir().join(format!("cowork-sign-in-{}.txt", std::process::id()));
    std::fs::write(&path, "x").unwrap();
    let offer = || host.files().offer(std::slice::from_ref(&path)).unwrap();
    host.adopt(tokens("r1", "a")).unwrap();
    offer();
    host.adopt(tokens("r2", "a")).unwrap();
    assert_eq!(host.files().len(), 1);
    host.adopt(tokens("r3", "b")).unwrap();
    assert!(host.files().is_empty());
    // Nor does whoever comes after a session that ended by itself.
    offer();
    let dead = host.current_sign_in().unwrap();
    host.forget_dead_credential(&dead, AuthError::SessionExpired("x".into()));
    assert!(host.files().is_empty());
    std::fs::remove_file(&path).unwrap();
}

#[test]
fn a_new_sign_in_is_not_asked_for_again_at_once() {
    let sign_in = of_session("s", "a");
    assert!(sign_in.just_made(NOW + 599));
    assert!(!sign_in.just_made(NOW + 600));
}

#[tokio::test]
async fn past_the_limit_the_sign_in_is_dropped_and_the_reason_is_told_once() {
    let host = host();
    host.adopt(tokens("r1", "a")).unwrap();
    let mut old = host.current_sign_in().unwrap();
    old.at -= TEN_HOURS;
    *host.refresh_cache.lock().unwrap() = Some(old);
    let why = AuthError::SessionExpired(MAX_AGE_REACHED.into());
    // Found by a call that needed a bearer: the keeper still tells the person, once.
    match host.bearer().await {
        Err(IpcError::Auth(err)) => assert_eq!(err, why),
        other => panic!("{other:?}"),
    }
    assert!(!host.status().authenticated);
    assert_eq!(host.tokens().load_refresh().unwrap(), None);
    assert!(!host.needs_renewal());
    assert_eq!(
        host.keep_alive().await,
        Some(("ended", Some(why.to_string())))
    );
    assert_eq!(host.keep_alive().await, None);
    realm(204, 1, &host).await;
}

#[test]
fn a_renewal_on_its_way_does_not_undo_a_sign_out_or_a_newer_sign_in() {
    let host = host();
    host.adopt(tokens("r1", "a")).unwrap();
    let before = host.current_sign_in().unwrap();
    host.sign_out().unwrap();
    assert!(
        host.keep(tokens("r2", "a"), before.at, Some(&before))
            .is_err()
    );
    assert_eq!(host.tokens().load_refresh().unwrap(), None);
    assert!(!host.status().authenticated);

    host.adopt(tokens("r3", "b")).unwrap();
    host.keep(tokens("r2", "a"), before.at, Some(&before))
        .unwrap();
    host.forget_dead_credential(&before, AuthError::SessionExpired("x".into()));
    assert_eq!(host.current_sign_in().unwrap().refresh.expose(), "r3");
    assert_eq!(host.subject().as_deref(), Some("b"));
    assert_eq!(host.take_ended(), None);
}

#[test]
fn an_old_session_is_ended_only_when_the_new_one_is_another() {
    let old = of_session("one", "a");
    assert!(old.may_end(None));
    assert!(old.may_end(Some(&of_session("two", "b"))));
    // Same browser, same Keycloak session: ending it would end the new sign-in.
    assert!(!old.may_end(Some(&of_session("one", "b"))));
    let unreadable = SignIn {
        refresh: Secret::new("opaque"),
        at: NOW,
    };
    assert!(!unreadable.may_end(Some(&old)));
    assert!(!old.may_end(Some(&unreadable)));
}

#[test]
fn signing_in_as_somebody_else_holds_the_machine() {
    // #3346. RED when the sign-in does not reach the link: the channel goes on.
    let mut host = host();
    let store = || Box::new(crate::keychain::MemorySecretStore::default());
    host.device = crate::runtime::DeviceRuntime::new(store(), store());
    host.adopt(tokens("r1", "a")).unwrap();
    let link = crate::runtime::holder::tests::link_of(Some("a"));
    host.device().adopt(link).unwrap();
    host.sign_out().unwrap();
    assert!(!host.device().of_another());
    host.adopt(tokens("r2", "b")).unwrap();
    assert!(host.device().of_another());
    host.sign_out().unwrap();
    assert!(host.device().of_another(), "not back to the work of \"a\"");
    host.adopt(tokens("r3", "a")).unwrap();
    assert!(!host.device().of_another());
}
