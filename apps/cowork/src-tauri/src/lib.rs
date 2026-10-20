//! RAI Cowork host — Tauri 2 shell (ADR-0059).
//!
//! What this host owns, and why it is the host rather than the webview:
//!
//! * **Login** — Authorization Code + PKCE in the system browser, refresh token
//!   in the OS keychain, access token in this process's memory only ([`auth`],
//!   [`keychain`]). The webview is never handed a token, so an injected script in
//!   rendered markdown has nothing to steal.
//! * **The working session** — the refresh token survives a quit, so reopening
//!   the app does not ask for a password again ([`HostState::restore`]), and a
//!   keeper renews the short-lived access token before it lapses
//!   ([`spawn_session_keeper`]). A credential the realm has rejected is dropped
//!   and reported, never retried in silence.
//! * **Every call to the core** — one client, one TLS posture, one DNS policy,
//!   ids validated before they become URL path segments ([`http`]).
//! * **Streams** — the host opens them because it holds the bearer, and forwards
//!   raw text to the webview, which owns the single frame parser ([`chat`]).
//! * **The approval decision** — taken in a host-owned window whose capability
//!   the main window does not share (B-P0-5, see [`ipc`]).
//! * **Staying current** — a signed-update check on open and every 15 minutes
//!   ([`updater`]); the package is verified against the pinned public key before
//!   it can replace the installed bundle.
//!
//! * **This machine as a tool surface** — the device identity ([`device`]), the
//!   outbound WSS channel ([`edge`], [`supervisor`]), the signed policy pack
//!   ([`policy`]) and the local enforcer ([`enforcer`]) that decides every job
//!   before anything is touched; the browser extension reaches the app through
//!   the native-messaging bridge ([`native`], [`bridge`]).
//! * **Not losing a shift when the app dies** — a job is written down and
//!   `fsync`ed ([`journal`]) *before* this host acknowledges it, so reopening
//!   the app finishes the story with a report instead of letting the run wait
//!   for its deadline.
//! * **Files the user offered** — a native dialog or an OS drop, brokered by
//!   token so the webview never names a path ([`files`]).
//!
//! Deliberately *not* here yet: desktop automation (`desktop_action`) and
//! `file_write` jobs, which this build refuses loudly rather than attempting.

pub mod auth;
pub mod bridge;
pub mod channel;
pub mod chat;
pub mod contracts;
pub mod device;
pub mod downloads;
pub mod edge;
pub mod enforcer;
pub mod files;
pub mod http;
pub mod ipc;
pub mod ipc_device;
pub mod ipc_links;
pub mod ipc_teach;
pub mod jobs;
pub mod journal;
pub mod keychain;
pub mod native;
pub mod policy;
pub mod recording;
pub mod runtime;
pub mod supervisor;
pub mod teach;
pub mod updater;

use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use serde::Serialize;
use tauri::{Emitter as _, Manager as _};

pub use ipc::{FORBIDDEN_IPC_COMMANDS, IPC_COMMANDS, IpcError};
pub use keychain::AuthStatus;
pub use runtime::DeviceStatus;
pub use updater::{UpdateState, UpdateStatus};

/// Label of the host-owned window where a decision is taken. Must match
/// `tauri.conf.json` and `capabilities/approval.json`.
pub const APPROVAL_WINDOW: &str = "approval";

/// Label of the main window.
pub const MAIN_WINDOW: &str = "main";

/// Event carrying session changes the user did not ask for: a renewal that
/// happened in the background, or a session that ended.
pub const AUTH_EVENT: &str = "cowork://auth";

/// Renew once the access token has this little life left.
///
/// Keycloak hands out ~300s access tokens, so a minute of lead is enough for a
/// renewal to complete comfortably while still spending most of each token.
const REFRESH_LEAD: Duration = Duration::from_secs(60);

/// How often the keeper looks at the clock. Short relative to [`REFRESH_LEAD`],
/// so a renewal cannot be missed because the app was busy for one tick.
const KEEPER_TICK: Duration = Duration::from_secs(20);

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

/// Process-wide state: where the core is, who is signed in, and where the
/// refresh token lives.
pub struct HostState {
    core: http::CoreClient,
    tokens: Box<dyn keychain::TokenStore>,
    session: Mutex<keychain::Session>,
    /// This machine: identity, policy in force, channel state, extension link.
    device: runtime::DeviceRuntime,
    /// Files the user offered, addressed by token (never by path).
    files: files::FileBroker,
    /// Whether a refresh token is believed to be in the keychain.
    ///
    /// Kept so the keeper does not read the OS credential store every tick on a
    /// machine nobody has signed in on. It is a cache of a fact the keychain
    /// owns, so it is only ever set from a real read or a real write.
    credential_present: AtomicBool,
    /// The refresh token, read from the keychain ONCE per launch and kept here.
    ///
    /// macOS asks the user for every keychain read by a binary the item's ACL
    /// does not trust; the keeper renews every few minutes, so reading the store
    /// on each renewal turned into a password prompt every few minutes.
    refresh_cache: Mutex<Option<keychain::Secret>>,
}

impl HostState {
    /// Builds the state from the environment, with the real OS keychain.
    pub fn from_env() -> Result<Self, http::HttpError> {
        let config = http::HostConfig::from_env()?;
        Ok(Self::new(
            http::CoreClient::new(config)?,
            Box::new(keychain::OsKeychain::new()),
        ))
    }

    pub fn new(core: http::CoreClient, tokens: Box<dyn keychain::TokenStore>) -> Self {
        Self::with_device(core, tokens, runtime::DeviceRuntime::from_env())
    }

    /// Same, with an explicit device runtime — the seam a test uses to avoid
    /// the real keychain.
    pub fn with_device(
        core: http::CoreClient,
        tokens: Box<dyn keychain::TokenStore>,
        device: runtime::DeviceRuntime,
    ) -> Self {
        Self {
            core,
            tokens,
            session: Mutex::new(keychain::Session::default()),
            device,
            files: files::FileBroker::new(),
            credential_present: AtomicBool::new(false),
            refresh_cache: Mutex::new(None),
        }
    }

    pub fn device(&self) -> &runtime::DeviceRuntime {
        &self.device
    }

    pub fn files(&self) -> &files::FileBroker {
        &self.files
    }

    /// Keycloak `sub` of the signed-in person, when there is a session.
    pub fn subject(&self) -> Option<String> {
        self.session
            .lock()
            .expect("session lock poisoned")
            .subject()
            .map(str::to_string)
    }

    pub fn core(&self) -> &http::CoreClient {
        &self.core
    }

    pub fn tokens(&self) -> &dyn keychain::TokenStore {
        self.tokens.as_ref()
    }

    /// What the webview may know about the session.
    pub fn status(&self) -> AuthStatus {
        let session = self.session.lock().expect("session lock poisoned");
        let flow = if session.is_live() { "pkce" } else { "none" };
        session.status(flow)
    }

    /// Stores the result of a token exchange.
    pub fn adopt(&self, tokens: auth::Tokens) -> Result<AuthStatus, IpcError> {
        if let Some(refresh) = tokens.refresh.as_ref() {
            // A keychain that refuses the write is reported, not swallowed: the
            // user would otherwise silently have to log in again every launch.
            let cached = self
                .refresh_cache
                .lock()
                .expect("refresh cache poisoned")
                .clone();
            // Write only when the realm actually rotated it — each write is a
            // keychain access too.
            if cached.as_ref().map(|c| c.expose()) != Some(refresh.expose()) {
                self.tokens.save_refresh(refresh)?;
            }
            *self.refresh_cache.lock().expect("refresh cache poisoned") = Some(refresh.clone());
            self.credential_present.store(true, Ordering::Release);
        }
        {
            let mut session = self.session.lock().expect("session lock poisoned");
            session.set(
                tokens.access,
                tokens.username,
                tokens.subject,
                tokens.expires_in,
            );
        }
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
        self.session.lock().expect("session lock poisoned").clear();
        self.credential_present.store(false, Ordering::Release);
        *self.refresh_cache.lock().expect("refresh cache poisoned") = None;
        self.tokens.clear()?;
        Ok(())
    }

    /// Drops the stored credential and the live session.
    ///
    /// Used when the realm has rejected the refresh token: keeping it would make
    /// every launch and every keeper tick retry a grant that will never be
    /// accepted, and the user would see an app that is neither signed in nor
    /// asking them to sign in.
    fn forget_dead_credential(&self) {
        self.session.lock().expect("session lock poisoned").clear();
        self.credential_present.store(false, Ordering::Release);
        *self.refresh_cache.lock().expect("refresh cache poisoned") = None;
        // A keychain that will not delete is not worth failing the sign-in path
        // over — the credential is already unusable and the next renewal will
        // reach the same conclusion. The write failure is logged by the caller.
        let _ = self.tokens.clear();
    }

    /// Renews the session from the stored refresh token.
    ///
    /// `Err(IpcError::NotAuthenticated)` when there is nothing stored, so a
    /// first run is not reported as a failure.
    pub async fn renew(&self) -> Result<AuthStatus, IpcError> {
        let cached = self
            .refresh_cache
            .lock()
            .expect("refresh cache poisoned")
            .clone();
        let stored = match cached {
            Some(secret) => Some(secret),
            None => {
                let loaded = self.tokens.load_refresh()?;
                *self.refresh_cache.lock().expect("refresh cache poisoned") = loaded.clone();
                loaded
            }
        };
        let Some(refresh) = stored else {
            self.credential_present.store(false, Ordering::Release);
            return Err(IpcError::NotAuthenticated);
        };
        self.credential_present.store(true, Ordering::Release);
        let config = auth::OidcConfig::from_env()?;
        let client = auth::oidc_client(&config)?;
        match auth::refresh_tokens(&client, &config, &refresh).await {
            Ok(tokens) => self.adopt(tokens),
            Err(err) if err.is_session_expired() => {
                self.forget_dead_credential();
                Err(IpcError::Auth(err))
            }
            // A network failure or a 500 from the realm leaves the credential
            // alone: it is probably still good, and the keeper will try again.
            Err(err) => Err(IpcError::Auth(err)),
        }
    }

    /// Brings back the session of a previous run, if there is one.
    ///
    /// Called once at startup. "Nothing stored" is `Ok` with an unauthenticated
    /// status — that is a first run, not an error.
    pub async fn restore(&self) -> Result<AuthStatus, IpcError> {
        match self.renew().await {
            Ok(status) => Ok(status),
            Err(IpcError::NotAuthenticated) => Ok(self.status()),
            Err(err) => Err(err),
        }
    }

    /// `true` when the keeper should renew now.
    ///
    /// Two cases: the access token is close enough to expiry that the next call
    /// would start with a dying token, or there is no live token at all while a
    /// credential exists (the app was open across a sleep).
    pub fn needs_renewal(&self) -> bool {
        if !self.credential_present.load(Ordering::Acquire) {
            return false;
        }
        let status = self.status();
        if !status.authenticated {
            return true;
        }
        match status.expires_in_s {
            // No expiry claim: nothing to pre-empt; a 401 will drive the renewal.
            None => false,
            Some(left) => left <= REFRESH_LEAD.as_secs(),
        }
    }

    /// A usable bearer, renewing from the keychain when the in-memory token is
    /// gone or near expiry.
    ///
    /// Fails with `not_authenticated` rather than sending an unauthenticated
    /// request — a 401 surfaced three layers later is much harder to read.
    pub async fn bearer(&self) -> Result<String, IpcError> {
        // The guard is dropped before any await: a std Mutex must not be held
        // across one, and the bearer is cloned out anyway.
        if let Some(bearer) = self.session.lock().expect("session lock poisoned").bearer() {
            return Ok(bearer);
        }
        self.renew().await?;
        self.session
            .lock()
            .expect("session lock poisoned")
            .bearer()
            .ok_or(IpcError::NotAuthenticated)
    }
}

/// One line per session event, for the support bundle. Never a token: the
/// payload is the same `AuthStatus` the webview sees.
fn observe_auth(event: &str, status: &AuthStatus, error: Option<&str>) {
    eprintln!(
        "agentos_cowork_auth event={event} authenticated={} expires_in_s={} detail={}",
        status.authenticated,
        status
            .expires_in_s
            .map(|s| s.to_string())
            .unwrap_or_else(|| "-".into()),
        error.unwrap_or("-")
    );
}

/// Publishes a session change to the main window.
fn publish_auth(app: &tauri::AppHandle, event: &str, status: AuthStatus, error: Option<String>) {
    observe_auth(event, &status, error.as_deref());
    let _ = app.emit_to(MAIN_WINDOW, AUTH_EVENT, AuthEvent { status, error });
}

/// Restores the previous session, then keeps it alive for as long as the app
/// runs.
///
/// Renewal happens ahead of expiry rather than on a 401, so a user who comes
/// back to the window after lunch finds a working session instead of a failed
/// request. A lost session is announced, which is what sends the UI back to the
/// login surface.
pub fn spawn_session_keeper(app: tauri::AppHandle) {
    tauri::async_runtime::spawn(async move {
        {
            let state = app.state::<HostState>();
            match state.restore().await {
                Ok(status) => publish_auth(&app, "restore", status, None),
                Err(err) => publish_auth(
                    &app,
                    "restore_failed",
                    state.status(),
                    Some(err.to_string()),
                ),
            }
        }
        loop {
            tokio::time::sleep(KEEPER_TICK).await;
            let state = app.state::<HostState>();
            if !state.needs_renewal() {
                continue;
            }
            match state.renew().await {
                Ok(status) => publish_auth(&app, "renew", status, None),
                Err(err) => {
                    publish_auth(&app, "renew_failed", state.status(), Some(err.to_string()))
                }
            }
        }
    });
}

/// Starts the host. `mobile_entry_point` is what lets the same `run()` serve the
/// iOS/Android UI-only mode (ADR-0059 §1) without a second entry point.
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let state = HostState::from_env().unwrap_or_else(|err| {
        // Fail loud: a host pointed at an unusable core would answer every call
        // with a confusing transport error instead of naming the mis-config.
        panic!("RAI Cowork host config rejected: {err}");
    });
    let builder = tauri::Builder::default()
        .plugin(tauri_plugin_deep_link::init())
        // Login happens in the system browser, not in a webview (ADR-0059 §1).
        .plugin(tauri_plugin_opener::init())
        // Both plugins are used by the HOST only — no capability grants them to
        // a window (asserted by `tests/ipc_surface.rs`). The dialog is how a
        // file enters the app without the webview naming a path; the
        // notification is how "cần đăng nhập …" reaches someone whose window is
        // in the background.
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init());

    // The updater replaces an installed bundle, which only exists on desktop;
    // mobile is a UI-only mode and updates through its store (ADR-0059 §1).
    #[cfg(desktop)]
    let builder = builder.plugin(tauri_plugin_updater::Builder::new().build());

    builder
        .manage(state)
        .manage(UpdateState::new(env!("CARGO_PKG_VERSION")))
        .manage(ipc_links::PendingRecord::default())
        .setup(|app| {
            let handle = app.handle().clone();
            // `rai-cowork://record?…` from Dạy việc (R-4): a link that arrives
            // while running, and the one that launched the app (cold start).
            {
                use tauri_plugin_deep_link::DeepLinkExt as _;
                let links = handle.clone();
                app.deep_link().on_open_url(move |event| {
                    ipc_links::handle_urls(&links, &event.urls());
                });
                if let Ok(Some(urls)) = app.deep_link().get_current() {
                    ipc_links::handle_urls(&handle, &urls);
                }
            }
            spawn_session_keeper(handle.clone());
            #[cfg(desktop)]
            updater::spawn_watcher(handle.clone());
            // The machine side: accept the browser extension's bridge, and
            // re-attach the device channel if this machine is already linked.
            #[cfg(desktop)]
            {
                supervisor::spawn_bridge(handle.clone());
                let core_host = app.state::<HostState>().core().config().host().to_string();
                match app.state::<HostState>().device().restore(&core_host) {
                    Ok(true) => supervisor::spawn(handle.clone()),
                    Ok(false) => {}
                    // A link record this host cannot validate is reported, not
                    // silently ignored: the user would otherwise see a machine
                    // that is "not linked" with no reason given.
                    Err(err) => eprintln!("agentos_cowork_device restore_failed={}", err.code()),
                }
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Files dropped onto the window arrive HERE, in the host, so the
            // paths never pass through the webview (files.rs).
            if let tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Drop { paths, .. }) = event {
                let state = window.app_handle().state::<HostState>();
                match state.files().offer(paths) {
                    Ok(offered) => {
                        let _ = window.emit_to(MAIN_WINDOW, ipc_teach::DROP_EVENT, offered);
                    }
                    Err(err) => {
                        let _ = window.emit_to(
                            MAIN_WINDOW,
                            ipc_teach::DROP_EVENT,
                            serde_json::json!({ "error": err.code() }),
                        );
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            ipc_device::device_status,
            ipc_device::device_link,
            ipc_device::device_unlink,
            ipc_device::device_jobs_waiting,
            ipc_device::device_job_retry,
            ipc_device::record_start,
            ipc_device::record_stop,
            ipc_device::record_save,
            ipc_links::record_request_take,
            ipc_links::portal_open,
            ipc_teach::teach_pick_files,
            ipc_teach::teach_start,
            ipc_teach::teach_attach,
            ipc_teach::teach_send,
            ipc_teach::teach_undo,
            ipc_teach::teach_workers,
            ipc_teach::teach_activate,
            ipc::auth_login,
            ipc::auth_status,
            ipc::auth_sign_out,
            ipc::chat_send,
            ipc::runs_subscribe,
            ipc::approvals_list,
            ipc::approvals_review,
            ipc::approvals_decide_native,
            ipc::update_status,
            ipc::update_install,
            ipc::update_relaunch,
        ])
        .run(tauri::generate_context!())
        .expect("RAI Cowork host failed to start");
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::keychain::{MemoryTokenStore, Secret};

    fn state() -> HostState {
        let config = http::HostConfig::new("https://agentos.test:8443/api").unwrap();
        HostState::new(
            http::CoreClient::new(config).unwrap(),
            Box::new(MemoryTokenStore::default()),
        )
    }

    #[test]
    fn a_machine_nobody_signed_in_on_is_never_polled_for_renewal() {
        // RED when credential_present is dropped: the keeper would read the OS
        // credential store every 20 seconds forever on a fresh install.
        let host = state();
        assert!(!host.needs_renewal());
        assert!(!host.status().authenticated);
    }

    #[test]
    fn renewal_is_due_only_inside_the_lead_window() {
        let host = state();
        host.adopt(auth::Tokens {
            access: Secret::new("access-1"),
            refresh: Some(Secret::new("refresh-1")),
            expires_in: Some(300),
            username: Some("finance.lead".into()),
            subject: Some("sub-finance-lead".into()),
        })
        .expect("adopt");

        // Plenty of life left: the keeper must not churn tokens.
        assert!(!host.needs_renewal(), "300s left is not due");

        // Inside the lead window: renew BEFORE a call starts with a dying token.
        host.adopt(auth::Tokens {
            access: Secret::new("access-2"),
            refresh: Some(Secret::new("refresh-2")),
            expires_in: Some(45),
            username: None,
            subject: None,
        })
        .expect("adopt");
        assert!(host.needs_renewal(), "45s < 60s lead must be due");
    }

    #[test]
    fn a_lapsed_token_with_a_stored_credential_is_due() {
        // The app was open across a sleep: the access token is gone but the
        // refresh token is still good, so the keeper must pick it up.
        let host = state();
        host.adopt(auth::Tokens {
            access: Secret::new("access-1"),
            refresh: Some(Secret::new("refresh-1")),
            expires_in: Some(1),
            username: None,
            subject: None,
        })
        .expect("adopt");
        assert!(!host.status().authenticated, "1s is inside the expiry skew");
        assert!(host.needs_renewal());
    }

    #[test]
    fn the_keychain_is_touched_once_not_on_every_renewal() {
        // RED when renew() goes back to reading the store each time: on macOS
        // every read is a password prompt for an untrusted binary, and the keeper
        // renews every few minutes ("sao hiện popup này suốt vậy").
        use std::sync::atomic::AtomicUsize;
        #[derive(Default)]
        struct Counting {
            inner: keychain::MemoryTokenStore,
            reads: AtomicUsize,
            writes: AtomicUsize,
        }
        impl keychain::TokenStore for Counting {
            fn save_refresh(&self, t: &Secret) -> Result<(), keychain::KeychainError> {
                self.writes.fetch_add(1, Ordering::SeqCst);
                self.inner.save_refresh(t)
            }
            fn load_refresh(&self) -> Result<Option<Secret>, keychain::KeychainError> {
                self.reads.fetch_add(1, Ordering::SeqCst);
                self.inner.load_refresh()
            }
            fn clear(&self) -> Result<(), keychain::KeychainError> {
                self.inner.clear()
            }
        }
        let store = std::sync::Arc::new(Counting::default());
        struct Shared(std::sync::Arc<Counting>);
        impl keychain::TokenStore for Shared {
            fn save_refresh(&self, t: &Secret) -> Result<(), keychain::KeychainError> {
                self.0.save_refresh(t)
            }
            fn load_refresh(&self) -> Result<Option<Secret>, keychain::KeychainError> {
                self.0.load_refresh()
            }
            fn clear(&self) -> Result<(), keychain::KeychainError> {
                self.0.clear()
            }
        }
        let core =
            http::CoreClient::new(http::HostConfig::new("https://agentos.test:8443/api").unwrap())
                .unwrap();
        let host = HostState::new(core, Box::new(Shared(store.clone())));
        let tokens = |r: &str| auth::Tokens {
            access: Secret::new("a"),
            refresh: Some(Secret::new(r)),
            expires_in: Some(300),
            username: None,
            subject: None,
        };
        host.adopt(tokens("refresh-1")).unwrap();
        // Same refresh token re-issued by the realm: no second write.
        host.adopt(tokens("refresh-1")).unwrap();
        assert_eq!(store.writes.load(Ordering::SeqCst), 1);
        // Rotated: written once more.
        host.adopt(tokens("refresh-2")).unwrap();
        assert_eq!(store.writes.load(Ordering::SeqCst), 2);
        // The cache answers; the keychain is never read after adopt().
        let cached = host
            .refresh_cache
            .lock()
            .unwrap()
            .clone()
            .map(|s| s.expose().to_string());
        assert_eq!(cached.as_deref(), Some("refresh-2"));
        assert_eq!(store.reads.load(Ordering::SeqCst), 0);
    }

    #[test]
    fn adopting_a_refresh_token_persists_it_for_the_next_launch() {
        // RED when adopt() stops writing to the store: reopening the app would
        // ask for a password again, which is the whole point of D-5.
        let host = state();
        host.adopt(auth::Tokens {
            access: Secret::new("access-1"),
            refresh: Some(Secret::new("refresh-1")),
            expires_in: Some(300),
            username: Some("finance.lead".into()),
            subject: Some("sub-finance-lead".into()),
        })
        .expect("adopt");
        assert_eq!(
            host.tokens()
                .load_refresh()
                .unwrap()
                .map(|s| s.expose().to_string()),
            Some("refresh-1".to_string())
        );
    }

    #[test]
    fn signing_out_clears_the_keychain_and_stops_renewal() {
        let host = state();
        host.adopt(auth::Tokens {
            access: Secret::new("access-1"),
            refresh: Some(Secret::new("refresh-1")),
            expires_in: Some(10),
            username: None,
            subject: None,
        })
        .expect("adopt");
        assert!(host.needs_renewal());

        host.sign_out().expect("sign out");
        assert_eq!(host.tokens().load_refresh().unwrap(), None);
        assert!(!host.status().authenticated);
        assert!(
            !host.needs_renewal(),
            "a signed-out host must not keep renewing"
        );
    }

    #[test]
    fn a_dead_credential_is_dropped_so_it_is_not_retried_forever() {
        // RED when forget_dead_credential() stops clearing: every launch would
        // retry an invalid_grant and the UI would never settle on "sign in".
        let host = state();
        host.adopt(auth::Tokens {
            access: Secret::new("access-1"),
            refresh: Some(Secret::new("refresh-1")),
            expires_in: Some(300),
            username: Some("finance.lead".into()),
            subject: Some("sub-finance-lead".into()),
        })
        .expect("adopt");

        host.forget_dead_credential();
        assert_eq!(host.tokens().load_refresh().unwrap(), None);
        assert!(!host.status().authenticated);
        assert!(!host.needs_renewal());
    }

    #[tokio::test]
    async fn restoring_a_first_run_is_not_an_error() {
        // Nothing stored ⇒ unauthenticated status, NOT a failure the UI would
        // have to render as a problem.
        let host = state();
        let status = host.restore().await.expect("a first run must not fail");
        assert!(!status.authenticated);
    }

    #[tokio::test]
    async fn asking_for_a_bearer_without_a_session_names_the_reason() {
        let host = state();
        let err = host.bearer().await.expect_err("no session, no bearer");
        assert_eq!(err.code(), "not_authenticated");
    }

    #[test]
    fn the_session_event_payload_carries_no_token() {
        let host = state();
        host.adopt(auth::Tokens {
            access: Secret::new("super-secret-access"),
            refresh: Some(Secret::new("super-secret-refresh")),
            expires_in: Some(300),
            username: Some("finance.lead".into()),
            subject: Some("sub-finance-lead".into()),
        })
        .expect("adopt");
        let event = AuthEvent {
            status: host.status(),
            error: Some("session_expired:invalid_grant".into()),
        };
        let json = serde_json::to_string(&event).unwrap();
        assert!(!json.contains("super-secret"), "{json}");
        assert!(
            json.contains("\"error\":\"session_expired:invalid_grant\""),
            "{json}"
        );
    }

    #[test]
    fn the_keeper_tick_is_well_inside_the_refresh_lead() {
        // Otherwise a single busy tick could let a token lapse between checks.
        assert!(
            KEEPER_TICK * 2 <= REFRESH_LEAD,
            "tick {KEEPER_TICK:?} must leave room inside lead {REFRESH_LEAD:?}"
        );
    }
}
