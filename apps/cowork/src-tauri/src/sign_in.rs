//! The sign-in this app holds: its own Keycloak session, and how long it lasts (#3301).
//!
//! Cowork asks for `offline_access`, so Keycloak gives it a session apart from the
//! browser's: signing in to or out of the Portal no longer ends it. That session has
//! no maximum on the realm (30 days idle), so the limit lives HERE: [`MAX_AGE`] after
//! the person signed in, the host drops it and asks again.
//!
//! The time of the sign-in is stored WITH the token, in the one keychain entry
//! ([`SignIn::encode`]): a token whose sign-in time is unknown cannot exist. An entry
//! written by an older build has none (and holds the browser's session), so it is
//! dropped and the person signs in once.
//!
//! A sign-in this app no longer uses is ended on the realm too, or it would stay usable
//! for weeks to whoever copied it: it goes on one list ([`HostState::end_old_sessions`]),
//! which the keeper works off, so a machine that was offline tries again.

use std::sync::Arc;
use std::sync::atomic::{AtomicU32, Ordering};
use std::time::{Duration, SystemTime};

use crate::auth::{self, Tokens};
use crate::ipc::IpcError;
use crate::keychain::{AuthStatus, Secret};
use crate::{HostState, REFRESH_LEAD};

/// A person signs in again this long after the last time, whatever the realm allows.
pub const MAX_AGE: Duration = Duration::from_secs(10 * 60 * 60);

/// A sign-in dated later than now by more than this is not believed: the clock moved.
const CLOCK_SLACK_S: u64 = 300;

/// A sign-in this young is the best there is: asking for another would loop, e.g. on a
/// machine whose clock is wrong.
const JUST_MADE_S: u64 = 10 * 60;

/// Tries to end an old session, one a keeper tick (20 s): half an hour without network.
const END_TRIES: u32 = 90;

/// `detail` of the `session_expired` error when the limit was reached.
pub const MAX_AGE_REACHED: &str = "max_age";

/// `detail` of the `session_expired` error for an older build's keychain entry.
pub const OLDER_BUILD: &str = "older_build";

/// Seconds since the epoch.
pub fn now_s() -> u64 {
    SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or_default()
}

/// A refresh token and when its owner signed in. `Debug` is safe: [`Secret`] redacts.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SignIn {
    pub refresh: Secret,
    pub at: u64,
}

impl SignIn {
    /// `<epoch seconds>.<token>` — one keychain value, so the two cannot drift apart.
    pub fn encode(&self) -> Secret {
        Secret::new(format!("{}.{}", self.at, self.refresh.expose()))
    }

    /// `None` for an entry without a time (an older build: a bare JWT).
    pub fn decode(stored: &Secret) -> Option<Self> {
        let (at, token) = stored.expose().split_once('.')?;
        let at = at.parse().ok()?;
        (!token.is_empty()).then(|| Self {
            refresh: Secret::new(token),
            at,
        })
    }

    /// Seconds this sign-in may still be used; 0 when the clock cannot be believed.
    pub fn left_s(&self, now: u64) -> u64 {
        if self.at > now + CLOCK_SLACK_S {
            return 0;
        }
        MAX_AGE
            .as_secs()
            .saturating_sub(now.saturating_sub(self.at))
    }

    /// Over as soon as a renewal would be due: the keeper then asks once, not every tick.
    pub fn is_over(&self, now: u64) -> bool {
        self.left_s(now) <= REFRESH_LEAD.as_secs()
    }

    pub fn just_made(&self, now: u64) -> bool {
        now.saturating_sub(self.at) < JUST_MADE_S
    }

    /// May `self` be ended on the realm while `current` is in use? Signing in again in the
    /// same browser continues the SAME Keycloak session, and ending it through the old
    /// token ends the new one too (measured on the CI realm).
    pub fn may_end(&self, current: Option<&SignIn>) -> bool {
        let Some(current) = current else { return true };
        match (
            auth::session_id(&self.refresh),
            auth::session_id(&current.refresh),
        ) {
            (Some(old), Some(new)) => old != new,
            _ => false,
        }
    }
}

/// Counts a login or a logout in the browser for as long as it lives. Owned, so a task
/// that waits for the browser can hold it (#3374).
pub struct SigningIn(Arc<AtomicU32>);

impl Drop for SigningIn {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::AcqRel);
    }
}

impl HostState {
    /// No old session is ended while the person is at the login page: the new sign-in may
    /// turn out to continue that very session. Nor while the browser logs the person out
    /// (#3374): through a company IdP the realm's logout page leaves for the IdP and comes
    /// back for that session, and an end on the realm meanwhile removes it, so the person
    /// lands on Keycloak's "Unexpected error when authenticating with identity provider".
    pub fn signing_in(&self) -> SigningIn {
        self.signing_in.fetch_add(1, Ordering::AcqRel);
        SigningIn(Arc::clone(&self.signing_in))
    }

    /// Puts a sign-in this app will not use on the list to end.
    fn retire(&self, old: SignIn) {
        let mut list = self.retired.lock().expect("retired lock poisoned");
        list.push((old, 0));
    }

    /// Tokens that arrived for a login the person had cancelled.
    pub fn discard(&self, tokens: Tokens) {
        if let Some(refresh) = tokens.refresh {
            self.retire(SignIn {
                refresh,
                at: now_s(),
            });
        }
    }

    /// Signs out here and holds every end on the realm until the returned [`SigningIn`] is
    /// dropped: the caller drops it once the browser is back from the realm's logout
    /// (#3374). The hold comes FIRST, so not even a keeper pass already running ends the
    /// session in between.
    pub fn sign_out_held(&self) -> (Result<(), IpcError>, SigningIn) {
        let held = self.signing_in();
        (self.sign_out(), held)
    }

    /// Ends the retired sessions on the realm. One that fails stays for the next call, up
    /// to [`END_TRIES`]; one the sign-in in use continues is left alone for good.
    pub async fn end_old_sessions(&self, config: &auth::OidcConfig) {
        self.end_listed(config, true).await;
    }

    /// The same when the app quits: the list lives in memory only, so what is not ended now
    /// stays usable on the realm for weeks. No login or logout in the browser can still use
    /// a session of this app, so nothing is held back.
    pub async fn end_old_sessions_at_exit(&self, config: &auth::OidcConfig) {
        self.end_listed(config, false).await;
    }

    async fn end_listed(&self, config: &auth::OidcConfig, hold: bool) {
        let held = || hold && self.signing_in.load(Ordering::Acquire) > 0;
        if held() {
            return;
        }
        let list = std::mem::take(&mut *self.retired.lock().expect("retired lock poisoned"));
        if list.is_empty() {
            return;
        }
        let client = auth::oidc_client(config);
        for (old, tries) in list {
            if held() {
                let mut list = self.retired.lock().expect("retired lock poisoned");
                list.push((old, tries)); // a login began during this pass
                continue;
            }
            if !old.may_end(self.current_sign_in().as_ref()) {
                continue;
            }
            let ended = match &client {
                Ok(client) => auth::end_session(client, config, &old.refresh).await,
                Err(err) => Err(err.clone()),
            };
            let Err(err) = ended else { continue };
            if tries + 1 < END_TRIES {
                let mut list = self.retired.lock().expect("retired lock poisoned");
                list.push((old, tries + 1));
            } else {
                eprintln!(
                    "agentos_cowork_auth event=old_session_not_ended detail={}",
                    err.code()
                );
            }
        }
    }

    /// One look at the clock by the keeper: renews when due, and answers what the person
    /// must be told: the event and, for a loss, the reason.
    pub async fn keep_alive(&self) -> Option<(&'static str, Option<String>)> {
        let mut told = None;
        if self.needs_renewal() {
            told = match self.renew().await {
                Ok(_) => Some(("renew", None)),
                // Signed out meanwhile: their own doing. Dead: told below.
                Err(IpcError::NotAuthenticated) => None,
                Err(IpcError::Auth(err)) if err.is_session_expired() => None,
                Err(err) => Some(("renew_failed", Some(err.to_string()))),
            };
        }
        // Whoever found the sign-in dead (this keeper, or a call that needed a bearer),
        // the person is told here.
        match self.take_ended() {
            Some(err) => Some(("ended", Some(err.to_string()))),
            None => told,
        }
    }

    /// Is the sign-in in use past its limit, whatever the session believes? The clock may
    /// have been set back since the session was made.
    pub(crate) fn sign_in_is_over(&self) -> bool {
        self.current_sign_in().is_some_and(|s| s.is_over(now_s()))
    }

    /// The sign-in in use, from memory alone.
    pub fn current_sign_in(&self) -> Option<SignIn> {
        self.refresh_cache
            .lock()
            .expect("refresh cache poisoned")
            .clone()
    }

    /// Takes the reason the last sign-in ended by itself, once. Any call may be the one
    /// that finds it dead; the keeper is the one that tells the person.
    pub fn take_ended(&self) -> Option<auth::AuthError> {
        self.ended.lock().expect("ended lock poisoned").take()
    }

    /// Stores a NEW sign-in: the person was just at the login page.
    pub fn adopt(&self, tokens: Tokens) -> Result<AuthStatus, IpcError> {
        let before = self.subject();
        let replaced = self.current_sign_in();
        let refresh = tokens.refresh.clone();
        let status = match self.keep(tokens, now_s(), None) {
            Ok(status) => status,
            Err(err) => {
                // The keychain refused it, so nobody will ever use it.
                if let Some(refresh) = refresh {
                    self.retire(SignIn {
                        refresh,
                        at: now_s(),
                    });
                }
                return Err(err);
            }
        };
        if let Some(replaced) = replaced.filter(|old| self.current_sign_in().as_ref() != Some(old))
        {
            self.retire(replaced);
        }
        *self.ended.lock().expect("ended lock poisoned") = None;
        if before.is_some() && before != self.subject() {
            self.files().clear(); // offered by the person who was signed in before
        }
        Ok(status)
    }

    /// Stores what the realm answered. `renewing` = the sign-in it was renewed from: when
    /// that is no longer the one in use (signed out, or signed in again meanwhile), the
    /// answer is dropped, or a sign-out would be undone by a renewal already on its way.
    fn keep(
        &self,
        mut tokens: Tokens,
        at: u64,
        renewing: Option<&SignIn>,
    ) -> Result<AuthStatus, IpcError> {
        let mut cache = self.refresh_cache.lock().expect("refresh cache poisoned");
        if renewing.is_some() && cache.as_ref() != renewing {
            drop(cache);
            let status = self.status();
            return if status.authenticated {
                Ok(status)
            } else {
                Err(IpcError::NotAuthenticated)
            };
        }
        if let Some(refresh) = tokens.refresh.clone() {
            let next = SignIn { refresh, at };
            // Write only when it changed: each write is a keychain access. A keychain
            // that refuses is reported, not swallowed: the user would otherwise silently
            // have to log in again every launch.
            if cache.as_ref() != Some(&next) {
                self.tokens.save_refresh(&next.encode())?;
            }
            *cache = Some(next);
            self.credential_present.store(true, Ordering::Release);
        }
        // The access token may outlive the sign-in; what this app may use does not.
        let left = SignIn {
            refresh: Secret::new(""),
            at,
        }
        .left_s(now_s());
        tokens.expires_in = Some(tokens.expires_in.map_or(left, |s| s.min(left)));
        self.session
            .lock()
            .expect("session lock poisoned")
            .adopt(tokens);
        if let Some(person) = self.subject() {
            self.device().signed_in(&person);
        }
        drop(cache);
        Ok(self.status())
    }

    /// Forgets the session (memory + keychain).
    ///
    /// The device link is deliberately left alone: the machine stays enrolled
    /// across a sign-out, and unlinking it is its own action
    /// (`device_unlink`). The offered files ARE dropped — they belong to the
    /// person who chose them.
    pub fn sign_out(&self) -> Result<(), IpcError> {
        self.files.clear();
        let mut cache = self.refresh_cache.lock().expect("refresh cache poisoned");
        self.session.lock().expect("session lock poisoned").clear();
        self.credential_present.store(false, Ordering::Release);
        if let Some(old) = cache.take() {
            self.retire(old);
        }
        self.tokens.clear()?;
        Ok(())
    }

    /// Drops `dead` (memory + keychain) and keeps the reason for the keeper.
    ///
    /// Keeping it would make every launch and every keeper tick retry a grant that will
    /// never be accepted, and the user would see an app that is neither signed in nor
    /// asking them to sign in. A newer sign-in is left alone.
    pub(crate) fn forget_dead_credential(&self, dead: &SignIn, why: auth::AuthError) {
        let mut cache = self.refresh_cache.lock().expect("refresh cache poisoned");
        if cache.as_ref() != Some(dead) {
            return;
        }
        self.files.clear(); // the next person may be someone else
        self.session.lock().expect("session lock poisoned").clear();
        self.credential_present.store(false, Ordering::Release);
        *cache = None;
        *self.ended.lock().expect("ended lock poisoned") = Some(why);
        // A keychain that will not delete is not worth failing the sign-in path
        // over — the credential is already unusable and the next renewal will
        // reach the same conclusion.
        let _ = self.tokens.clear();
    }

    /// Told after every look at the session: with none to come back, a link whose holder is
    /// not known is its owner's (#3346).
    pub fn settle_holder(&self) {
        // A keychain that cannot be read says nothing about who signed in.
        if self.device().waits_for_session() && matches!(self.load_sign_in(), Ok(None)) {
            self.device().nobody_signed_in();
        }
    }

    /// The sign-in in use, read from the keychain once per launch.
    fn load_sign_in(&self) -> Result<Option<SignIn>, IpcError> {
        let mut cache = self.refresh_cache.lock().expect("refresh cache poisoned");
        if cache.is_none()
            && let Some(stored) = self.tokens.load_refresh()?
        {
            *cache = SignIn::decode(&stored);
            if cache.is_none() {
                let _ = self.tokens.clear(); // an older build's entry (module docs)
                let why = auth::AuthError::SessionExpired(OLDER_BUILD.into());
                *self.ended.lock().expect("ended lock poisoned") = Some(why);
            }
        }
        self.credential_present
            .store(cache.is_some(), Ordering::Release);
        Ok(cache.clone())
    }

    /// Renews the session from the stored refresh token.
    ///
    /// `Err(IpcError::NotAuthenticated)` when there is nothing stored, so a
    /// first run is not reported as a failure.
    pub async fn renew(&self) -> Result<AuthStatus, IpcError> {
        let Some(current) = self.load_sign_in()? else {
            return Err(IpcError::NotAuthenticated);
        };
        if current.is_over(now_s()) {
            let why = auth::AuthError::SessionExpired(MAX_AGE_REACHED.into());
            self.forget_dead_credential(&current, why.clone());
            self.retire(current);
            return Err(IpcError::Auth(why));
        }
        let config = auth::OidcConfig::from_env()?;
        let client = auth::oidc_client(&config)?;
        match auth::refresh_tokens(&client, &config, &current.refresh).await {
            Ok(tokens) => self.keep(tokens, current.at, Some(&current)),
            Err(err) if err.is_session_expired() => {
                self.forget_dead_credential(&current, err.clone());
                Err(IpcError::Auth(err))
            }
            // A network failure or a 500 from the realm leaves the credential
            // alone: it is probably still good, and the keeper will try again.
            Err(err) => Err(IpcError::Auth(err)),
        }
    }
}

#[cfg(test)]
#[path = "sign_in_tests.rs"]
mod tests;
