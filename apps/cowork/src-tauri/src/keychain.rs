//! Where tokens live — and where they must never live.
//!
//! * **Refresh / offline token → OS keychain.** `keyring` v1 picks the platform
//!   store (Keychain Services on macOS, Credential Manager on Windows, Secret
//!   Service on *nix) — ADR-0059 §1 "refresh/offline token chỉ trong keychain OS".
//! * **Access token → memory of the host process only.** Never written to disk,
//!   never returned over IPC.
//! * **Neither ever reaches the webview.** There is no IPC command that returns
//!   one ([`AuthStatus`] is what the webview gets), and [`Secret`]'s `Debug` is
//!   hand-written so a stray `{:?}` in a log line cannot leak the value.
//!
//! [`TokenStore`] is a trait with an in-memory implementation because a unit test
//! must not touch the real keychain (it would prompt, and on a headless runner it
//! would fail for reasons that have nothing to do with the code under test).

use std::fmt;
use std::sync::Mutex;
use std::time::{Duration, SystemTime};

use serde::Serialize;

/// Keychain service name. Same string as the Tauri bundle identifier, so the
/// credential is attributable to this app in the OS UI.
pub const KEYCHAIN_SERVICE: &str = "vn.frt.raicowork";

/// Keychain account holding the refresh/offline token.
pub const REFRESH_TOKEN_ACCOUNT: &str = "refresh-token";

/// Keychain account holding this machine's Ed25519 device private key
/// (ADR-0066). A **separate** entry from the refresh token on purpose: signing
/// out must not destroy the machine's identity, and revoking the machine must
/// not sign the person out of the app.
pub const DEVICE_KEY_ACCOUNT: &str = "device-key";

/// Treat an access token as expired this long before its real expiry, so a call
/// does not start with a token that dies mid-flight.
const EXPIRY_SKEW: Duration = Duration::from_secs(30);

/// A string that must never be printed. Wraps every token in this host.
#[derive(Clone, PartialEq, Eq)]
pub struct Secret(String);

impl Secret {
    pub fn new(value: impl Into<String>) -> Self {
        Self(value.into())
    }

    /// The only way to read the value. Named so that every call site is greppable.
    pub fn expose(&self) -> &str {
        &self.0
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

impl fmt::Debug for Secret {
    /// Prints the length, never the value — enough to debug "empty vs present"
    /// without putting a bearer in a log file.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "Secret(<redacted {} chars>)", self.0.len())
    }
}

/// Failures of the credential store. Carries no secret material.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum KeychainError {
    /// The platform store could not be opened (locked keychain, no Secret
    /// Service, unsupported platform).
    #[error("keychain_unavailable:{0}")]
    Unavailable(String),
    #[error("keychain_write_failed:{0}")]
    Write(String),
    #[error("keychain_read_failed:{0}")]
    Read(String),
    /// The value is larger than the platform store accepts. Named rather than
    /// left to the store's own error, so the support bundle says what to fix.
    #[error("keychain_value_too_large:{bytes}>{limit}")]
    TooLarge { bytes: usize, limit: usize },
}

impl KeychainError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::Unavailable(_) => "keychain_unavailable",
            Self::Write(_) => "keychain_write_failed",
            Self::Read(_) => "keychain_read_failed",
            Self::TooLarge { .. } => "keychain_value_too_large",
        }
    }
}

/// Durable custody of the refresh token.
pub trait TokenStore: Send + Sync {
    fn save_refresh(&self, token: &Secret) -> Result<(), KeychainError>;
    /// `Ok(None)` = no credential stored yet (a first run), which is not an error.
    fn load_refresh(&self) -> Result<Option<Secret>, KeychainError>;
    fn clear(&self) -> Result<(), KeychainError>;
}

/// Durable custody of one named secret, for secrets that are **not** the session.
///
/// Kept separate from [`TokenStore`] rather than widening it: `TokenStore` is the
/// auth surface, and a trait that could also read the device key would let an
/// auth code path reach a signing key it has no business touching.
pub trait SecretStore: Send + Sync {
    fn save(&self, value: &Secret) -> Result<(), KeychainError>;
    /// `Ok(None)` = nothing stored yet (this machine is not linked), not an error.
    fn load(&self) -> Result<Option<Secret>, KeychainError>;
    fn clear(&self) -> Result<(), KeychainError>;
}

/// The real OS keychain.
pub struct OsKeychain {
    service: String,
    account: String,
}

impl OsKeychain {
    /// The refresh-token entry.
    pub fn new() -> Self {
        Self::for_account(REFRESH_TOKEN_ACCOUNT)
    }

    /// An entry under this app's service name, for a named account — e.g.
    /// [`DEVICE_KEY_ACCOUNT`].
    pub fn for_account(account: &str) -> Self {
        Self {
            service: KEYCHAIN_SERVICE.to_string(),
            account: account.to_string(),
        }
    }

    #[cfg(not(any(target_os = "ios", target_os = "android")))]
    fn entry(&self) -> Result<keyring::Entry, KeychainError> {
        keyring::Entry::new(&self.service, &self.account)
            .map_err(|e| KeychainError::Unavailable(describe(&e)))
    }

    /// iOS: `keyring` v1 sets no default store there, so the Apple "protected
    /// data" keychain is installed once here and entries come from
    /// `keyring_core` directly. Same `keyring::Error` type (a re-export), so the
    /// read/write/remove code below is shared.
    #[cfg(target_os = "ios")]
    fn entry(&self) -> Result<keyring_core::Entry, KeychainError> {
        static STORE: std::sync::OnceLock<Result<(), String>> = std::sync::OnceLock::new();
        STORE
            .get_or_init(|| {
                apple_native_keyring_store::protected::Store::new()
                    .map(|store| keyring_core::set_default_store(store))
                    .map_err(|e| describe(&e))
            })
            .clone()
            .map_err(KeychainError::Unavailable)?;
        keyring_core::Entry::new(&self.service, &self.account)
            .map_err(|e| KeychainError::Unavailable(describe(&e)))
    }

    /// Android: same gap as iOS, so the Keystore-backed store
    /// (`android_native_keyring_store::Store::new`, which reads the app context
    /// Tauri's runtime puts in `ndk-context`) is installed once here.
    #[cfg(target_os = "android")]
    fn entry(&self) -> Result<keyring_core::Entry, KeychainError> {
        static STORE: std::sync::OnceLock<Result<(), String>> = std::sync::OnceLock::new();
        STORE
            .get_or_init(|| {
                android_native_keyring_store::Store::new()
                    .map(|store| keyring_core::set_default_store(store))
                    .map_err(|e| describe(&e))
            })
            .clone()
            .map_err(KeychainError::Unavailable)?;
        keyring_core::Entry::new(&self.service, &self.account)
            .map_err(|e| KeychainError::Unavailable(describe(&e)))
    }

    fn write(&self, value: &Secret) -> Result<(), KeychainError> {
        if cfg!(windows) {
            fits_credential_manager(value.expose())?;
        }
        self.entry()?
            .set_password(value.expose())
            .map_err(|e| KeychainError::Write(describe(&e)))
    }

    fn read(&self) -> Result<Option<Secret>, KeychainError> {
        match self.entry()?.get_password() {
            Ok(value) => Ok(Some(Secret::new(value))),
            Err(keyring::Error::NoEntry) => Ok(None),
            Err(e) => Err(KeychainError::Read(describe(&e))),
        }
    }

    fn remove(&self) -> Result<(), KeychainError> {
        match self.entry()?.delete_credential() {
            Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
            Err(e) => Err(KeychainError::Write(describe(&e))),
        }
    }
}

impl Default for OsKeychain {
    fn default() -> Self {
        Self::new()
    }
}

impl TokenStore for OsKeychain {
    fn save_refresh(&self, token: &Secret) -> Result<(), KeychainError> {
        self.write(token)
    }

    fn load_refresh(&self) -> Result<Option<Secret>, KeychainError> {
        self.read()
    }

    fn clear(&self) -> Result<(), KeychainError> {
        self.remove()
    }
}

impl SecretStore for OsKeychain {
    fn save(&self, value: &Secret) -> Result<(), KeychainError> {
        self.write(value)
    }

    fn load(&self) -> Result<Option<Secret>, KeychainError> {
        self.read()
    }

    fn clear(&self) -> Result<(), KeychainError> {
        self.remove()
    }
}

/// Short, secret-free description of a `keyring` error.
///
/// Uses `Display` (truncated) rather than matching each variant: the crate's
/// error payloads carry platform detail, never the stored password, and matching
/// variant shapes would couple this host to the crate's internals for no gain.
fn describe(err: &keyring::Error) -> String {
    err.to_string().chars().take(120).collect()
}

/// Windows Credential Manager's largest credential blob
/// (`CRED_MAX_CREDENTIAL_BLOB_SIZE`, wincred.h).
pub const CREDENTIAL_MANAGER_BLOB_LIMIT: usize = 2560;

/// Checks a value against [`CREDENTIAL_MANAGER_BLOB_LIMIT`] the way `keyring`
/// stores it on Windows: as UTF-16LE, two bytes per code unit — so the limit is
/// 1 280 ASCII characters, not 2 560. A long offline token or a link record
/// that crosses it is refused by name here; it is never truncated (a truncated
/// token is a credential that silently stops working at the next refresh).
pub fn fits_credential_manager(value: &str) -> Result<(), KeychainError> {
    let bytes = value.encode_utf16().count() * 2;
    if bytes > CREDENTIAL_MANAGER_BLOB_LIMIT {
        return Err(KeychainError::TooLarge {
            bytes,
            limit: CREDENTIAL_MANAGER_BLOB_LIMIT,
        });
    }
    Ok(())
}

/// In-memory store for tests. Never used by the shipped host.
#[derive(Default)]
pub struct MemoryTokenStore {
    inner: Mutex<Option<Secret>>,
}

impl TokenStore for MemoryTokenStore {
    fn save_refresh(&self, token: &Secret) -> Result<(), KeychainError> {
        *self.inner.lock().expect("memory store poisoned") = Some(token.clone());
        Ok(())
    }

    fn load_refresh(&self) -> Result<Option<Secret>, KeychainError> {
        Ok(self.inner.lock().expect("memory store poisoned").clone())
    }

    fn clear(&self) -> Result<(), KeychainError> {
        *self.inner.lock().expect("memory store poisoned") = None;
        Ok(())
    }
}

/// In-memory [`SecretStore`] for tests — a unit test must never touch the real
/// keychain (it would prompt, and fail on a headless runner).
#[derive(Default)]
pub struct MemorySecretStore {
    inner: Mutex<Option<Secret>>,
}

impl MemorySecretStore {
    /// Seeds the store, for a test that starts from "this machine is linked".
    pub fn with_value(value: Secret) -> Self {
        Self {
            inner: Mutex::new(Some(value)),
        }
    }
}

impl SecretStore for MemorySecretStore {
    fn save(&self, value: &Secret) -> Result<(), KeychainError> {
        *self.inner.lock().expect("memory store poisoned") = Some(value.clone());
        Ok(())
    }

    fn load(&self) -> Result<Option<Secret>, KeychainError> {
        Ok(self.inner.lock().expect("memory store poisoned").clone())
    }

    fn clear(&self) -> Result<(), KeychainError> {
        *self.inner.lock().expect("memory store poisoned") = None;
        Ok(())
    }
}

/// The live session: the access token and who it belongs to, in host memory.
#[derive(Debug, Default)]
pub struct Session {
    access: Option<Secret>,
    username: Option<String>,
    /// Keycloak `sub` of the signed-in person. Used by device enrolment and by
    /// policy-pack scope checks; never shown and never sent as an identity.
    subject: Option<String>,
    expires_at: Option<SystemTime>,
    /// OIDC `id_token`, the `id_token_hint` of the SSO logout. Memory only like
    /// the access token: never written to the keychain, never sent over IPC.
    id_token: Option<Secret>,
}

impl Session {
    /// Replaces the session after a successful token exchange.
    pub fn set(
        &mut self,
        access: Secret,
        username: Option<String>,
        subject: Option<String>,
        expires_in: Option<u64>,
    ) {
        self.expires_at = expires_in.map(|s| SystemTime::now() + Duration::from_secs(s));
        self.access = Some(access);
        self.username = username;
        // A renewal that does not re-state the subject keeps the known one: the
        // person did not change, only their token did.
        if subject.is_some() {
            self.subject = subject;
        }
    }

    /// Replaces the session with the result of a token exchange or renewal.
    pub fn adopt(&mut self, tokens: crate::auth::Tokens) {
        self.set(
            tokens.access,
            tokens.username,
            tokens.subject,
            tokens.expires_in,
        );
        // Like the subject: a renewal that carries no id_token keeps the known one.
        if tokens.id_token.is_some() {
            self.id_token = tokens.id_token;
        }
    }

    /// Hands the id_token out once, for the SSO logout of a sign-out.
    pub fn take_id_token(&mut self) -> Option<Secret> {
        self.id_token.take()
    }

    pub fn clear(&mut self) {
        self.access = None;
        self.username = None;
        self.subject = None;
        self.expires_at = None;
        self.id_token = None;
    }

    /// `true` when there is a token that is not within [`EXPIRY_SKEW`] of expiry.
    pub fn is_live(&self) -> bool {
        if self.access.is_none() {
            return false;
        }
        match self.expires_at {
            // No expiry claim: trust the token until a 401 says otherwise.
            None => true,
            Some(at) => SystemTime::now() + EXPIRY_SKEW < at,
        }
    }

    /// The bearer, or `None` when there is nothing usable. Callers clone the
    /// string out because the lock must not be held across an await.
    pub fn bearer(&self) -> Option<String> {
        if !self.is_live() {
            return None;
        }
        self.access.as_ref().map(|s| s.expose().to_string())
    }

    pub fn username(&self) -> Option<&str> {
        self.username.as_deref()
    }

    pub fn subject(&self) -> Option<&str> {
        self.subject.as_deref()
    }

    fn expires_in_s(&self) -> Option<u64> {
        let at = self.expires_at?;
        at.duration_since(SystemTime::now())
            .ok()
            .map(|d| d.as_secs())
    }

    /// What the webview is allowed to know about the session.
    pub fn status(&self, flow: &'static str) -> AuthStatus {
        AuthStatus {
            authenticated: self.is_live(),
            username: self.username.clone(),
            expires_in_s: self.expires_in_s(),
            flow,
        }
    }
}

/// The webview's view of the session. Carries **no** token, by construction:
/// adding one here is the single change that would break the invariant, so
/// `auth_status_payload_never_carries_a_token` pins the serialized shape.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct AuthStatus {
    pub authenticated: bool,
    pub username: Option<String>,
    pub expires_in_s: Option<u64>,
    /// How the session was obtained — `pkce` or `none`.
    pub flow: &'static str,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_value_over_the_credential_manager_limit_is_refused_by_name() {
        // RED when the size check goes: Windows would store nothing (or a
        // caller would be tempted to truncate) and the error would be a generic
        // `keychain_write_failed`. Counted in UTF-16 bytes, like keyring does.
        assert_eq!(fits_credential_manager(&"a".repeat(1280)), Ok(()));
        let err = fits_credential_manager(&"a".repeat(1281)).unwrap_err();
        assert_eq!(
            err,
            KeychainError::TooLarge {
                bytes: 2562,
                limit: 2560
            }
        );
        assert_eq!(err.code(), "keychain_value_too_large");
        assert_eq!(err.to_string(), "keychain_value_too_large:2562>2560");
        // A non-BMP character is two UTF-16 units (four bytes).
        assert!(fits_credential_manager(&"\u{1F600}".repeat(640)).is_ok());
        assert!(fits_credential_manager(&"\u{1F600}".repeat(641)).is_err());
    }

    #[cfg(windows)]
    #[test]
    fn credential_manager_is_never_asked_to_store_an_oversized_value() {
        // RED when `write` stops calling the check on Windows: the store's own
        // error would come back as a generic `keychain_write_failed`. Refused
        // before the store is opened, so this runs without a logon session.
        let store = OsKeychain::for_account(&format!("t10-blob-limit-{}", std::process::id()));
        let err = SecretStore::save(&store, &Secret::new("x".repeat(1281))).unwrap_err();
        assert_eq!(err.code(), "keychain_value_too_large");
    }

    #[cfg(windows)]
    #[test]
    #[ignore = "needs an interactive logon session (an SSH key logon has none: \
                ERROR_NO_SUCH_LOGON_SESSION) — lane L6"]
    fn credential_manager_round_trips_a_value_at_the_limit() {
        // Real Credential Manager, on a throwaway account of this app's service
        // (never the refresh-token / device entries), deleted at the end.
        let store = OsKeychain::for_account(&format!("t10-blob-limit-{}", std::process::id()));
        let fits = Secret::new("y".repeat(1280));
        let saved = SecretStore::save(&store, &fits);
        let loaded = SecretStore::load(&store);
        SecretStore::clear(&store).expect("throwaway entry removed");
        saved.expect("a value at the limit is stored");
        assert_eq!(loaded.unwrap(), Some(fits), "stored whole, not truncated");
    }

    #[test]
    fn secret_debug_redacts_the_value() {
        let value = "eyJhbGciOiJSUzI1NiJ9.super-secret";
        let secret = Secret::new(value);
        let rendered = format!("{secret:?}");
        assert!(!rendered.contains("super-secret"), "{rendered}");
        // Length is computed, not hand-counted: the point of the assertion is
        // "shape, no value", and a wrong literal would make it fail for the
        // wrong reason.
        assert_eq!(
            rendered,
            format!("Secret(<redacted {} chars>)", value.len())
        );
    }

    #[test]
    fn memory_store_round_trips_and_clears() {
        let store = MemoryTokenStore::default();
        assert_eq!(store.load_refresh().unwrap(), None);
        store.save_refresh(&Secret::new("refresh-abc")).unwrap();
        assert_eq!(
            store
                .load_refresh()
                .unwrap()
                .map(|s| s.expose().to_string()),
            Some("refresh-abc".to_string())
        );
        store.clear().unwrap();
        assert_eq!(store.load_refresh().unwrap(), None);
    }

    #[test]
    fn the_device_key_lives_in_its_own_keychain_entry() {
        // RED when the device key is folded into the refresh-token entry: signing
        // out would then destroy this machine's identity, and revoking the
        // machine would sign the person out of the app. Two accounts, one
        // service, so both are still attributable to this app in the OS UI.
        assert_ne!(DEVICE_KEY_ACCOUNT, REFRESH_TOKEN_ACCOUNT);
        assert_eq!(OsKeychain::new().account, REFRESH_TOKEN_ACCOUNT);
        assert_eq!(
            OsKeychain::for_account(DEVICE_KEY_ACCOUNT).account,
            DEVICE_KEY_ACCOUNT
        );
        assert_eq!(
            OsKeychain::for_account(DEVICE_KEY_ACCOUNT).service,
            KEYCHAIN_SERVICE
        );
    }

    #[test]
    fn memory_secret_store_round_trips_and_clears() {
        let store = MemorySecretStore::default();
        assert_eq!(store.load().unwrap(), None);
        store.save(&Secret::new("device-key-bytes")).unwrap();
        assert_eq!(
            store.load().unwrap().map(|s| s.expose().to_string()),
            Some("device-key-bytes".to_string())
        );
        store.clear().unwrap();
        assert_eq!(store.load().unwrap(), None);
    }

    #[test]
    fn a_fresh_session_is_not_authenticated() {
        let session = Session::default();
        assert!(!session.is_live());
        assert_eq!(session.bearer(), None);
        assert!(!session.status("none").authenticated);
    }

    #[test]
    fn session_holds_a_live_token_and_drops_an_expired_one() {
        let mut session = Session::default();
        session.set(
            Secret::new("access-1"),
            Some("finance.lead".into()),
            Some("sub-1".into()),
            Some(300),
        );
        assert!(session.is_live());
        assert_eq!(session.bearer().as_deref(), Some("access-1"));
        assert_eq!(session.username(), Some("finance.lead"));

        // Inside the skew window ⇒ treated as already gone, so no call starts
        // with a token that dies mid-flight.
        session.set(Secret::new("access-2"), None, None, Some(5));
        assert!(!session.is_live());
        assert_eq!(session.bearer(), None);
    }

    #[test]
    fn clearing_a_session_removes_the_token_and_the_identity() {
        let mut session = Session::default();
        session.set(
            Secret::new("access-1"),
            Some("finance.lead".into()),
            Some("sub-1".into()),
            Some(300),
        );
        session.clear();
        assert!(!session.is_live());
        assert_eq!(session.username(), None);
    }

    #[test]
    fn session_debug_cannot_print_the_token() {
        let mut session = Session::default();
        session.set(Secret::new("access-token-value"), None, None, Some(300));
        let rendered = format!("{session:?}");
        assert!(!rendered.contains("access-token-value"), "{rendered}");
    }

    #[test]
    fn auth_status_payload_never_carries_a_token() {
        let mut session = Session::default();
        session.set(
            Secret::new("access-1"),
            Some("finance.lead".into()),
            Some("sub-1".into()),
            None,
        );
        let json = serde_json::to_string(&session.status("pkce")).unwrap();
        assert_eq!(
            json,
            r#"{"authenticated":true,"username":"finance.lead","expires_in_s":null,"flow":"pkce"}"#
        );
    }
}
