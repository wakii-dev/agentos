//! This machine's identity — the half of pairing that never leaves the laptop.
//!
//! What the server learns: a public key, a fingerprint, and signatures. What it
//! never learns: the private key, which is generated here and kept in the OS
//! keychain under its own account ([`keychain::DEVICE_KEY_ACCOUNT`]), so signing
//! out does not destroy the machine's identity and revoking the machine does not
//! sign the person out.
//!
//! The flow, against the contract in `contracts/openapi/agentos-core.yaml`:
//!
//! 1. `POST /devices/pairings` `{display_name}` → `{pairing_id, deep_link, …}`.
//!    Cowork can mint its own invitation because the call rides the user's own
//!    PKCE token — "Liên kết máy này" is one button, not a two-screen dance. A
//!    `rai-cowork://pair?code=…` deep link from the portal lands in the same
//!    place ([`pairing_code_from_deep_link`]).
//! 2. `POST /devices/enroll` `{pairing_token, pubkey_ed25519, os_info, proof}`
//!    → `DeviceEnrollResponse`. `proof` is possession of the private key, so a
//!    stolen pairing token alone enrols nothing.
//! 3. The response carries `gateway_url` and `server_signing_pubkey`. Both are
//!    checked before use: a server-supplied URL must not be able to aim a
//!    signing device at another host ([`validate_gateway_url`]), and the policy
//!    verification key must be a real Ed25519 point.

use base64::Engine as _;
use ed25519_dalek::{Signer as _, SigningKey, VerifyingKey};
use serde::Serialize;
use sha2::Digest as _;
use url::Url;

use crate::http::HttpError;
use crate::keychain::{KeychainError, Secret, SecretStore};

/// Base64url, unpadded — the encoding every key and signature on this boundary
/// uses (`DeviceEnrollRequest.pubkey_ed25519`, `.proof`, `EdgeFrameAuth.sig`).
pub const B64: base64::engine::general_purpose::GeneralPurpose =
    base64::engine::general_purpose::URL_SAFE_NO_PAD;

/// Ed25519 secret scalar length.
const SECRET_LEN: usize = 32;

/// Failures of pairing and device identity. Carries no key material.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum DeviceError {
    /// Nothing is stored: this machine has not been linked yet.
    #[error("device_not_linked")]
    NotLinked,
    /// The keychain held something that is not a usable key.
    #[error("device_key_corrupt:{0}")]
    KeyCorrupt(String),
    /// The server's answer did not match `DeviceEnrollResponse`.
    #[error("enroll_response_invalid:{0}")]
    Response(String),
    /// A `gateway_url` this host refuses to dial.
    #[error("gateway_url_rejected:{0}")]
    Gateway(String),
    /// A deep link that is not a pairing link.
    #[error("pairing_link_invalid:{0}")]
    PairingLink(String),
    #[error("{0}")]
    Keychain(#[from] KeychainError),
}

impl DeviceError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::NotLinked => "device_not_linked",
            Self::KeyCorrupt(_) => "device_key_corrupt",
            Self::Response(_) => "enroll_response_invalid",
            Self::Gateway(_) => "gateway_url_rejected",
            Self::PairingLink(_) => "pairing_link_invalid",
            Self::Keychain(inner) => inner.code(),
        }
    }
}

/// The machine's signing key. Never serialised, never logged, never sent.
pub struct DeviceKey(SigningKey);

impl std::fmt::Debug for DeviceKey {
    /// Prints the public fingerprint only — enough to tell two machines apart in
    /// a support bundle, useless to an attacker.
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "DeviceKey({})", self.fingerprint())
    }
}

impl DeviceKey {
    /// Reads the stored key, or mints one and stores it.
    ///
    /// A keychain write that fails is reported rather than swallowed: a key that
    /// exists only in memory would silently re-enrol the machine as a *new*
    /// device on every launch, leaving a trail of orphaned registrations.
    pub fn load_or_create(store: &dyn SecretStore) -> Result<Self, DeviceError> {
        if let Some(existing) = store.load()? {
            return Self::from_secret(&existing);
        }
        let key = Self::mint();
        key.save(store)?;
        Ok(key)
    }

    /// A new key, not stored yet.
    pub fn mint() -> Self {
        let mut raw = [0u8; SECRET_LEN];
        rand::fill(&mut raw);
        Self(SigningKey::from_bytes(&raw))
    }

    pub fn save(&self, store: &dyn SecretStore) -> Result<(), DeviceError> {
        store.save(&Secret::new(B64.encode(self.0.to_bytes())))?;
        Ok(())
    }

    /// Reads the stored key without creating one. `Err(NotLinked)` when absent.
    pub fn load(store: &dyn SecretStore) -> Result<Self, DeviceError> {
        match store.load()? {
            Some(secret) => Self::from_secret(&secret),
            None => Err(DeviceError::NotLinked),
        }
    }

    fn from_secret(secret: &Secret) -> Result<Self, DeviceError> {
        let raw = B64
            .decode(secret.expose())
            .map_err(|_| DeviceError::KeyCorrupt("not_base64url".into()))?;
        let bytes: [u8; SECRET_LEN] = raw
            .try_into()
            .map_err(|_| DeviceError::KeyCorrupt("length".into()))?;
        Ok(Self(SigningKey::from_bytes(&bytes)))
    }

    /// `pubkey_ed25519` as the enrolment request wants it: base64url, raw 32 bytes.
    pub fn public_b64(&self) -> String {
        B64.encode(self.0.verifying_key().to_bytes())
    }

    /// Lower-case hex SHA-256 of the public key — the `pubkey_fp` the server
    /// stores, so the two sides can be compared without moving the key.
    pub fn fingerprint(&self) -> String {
        let digest = sha2::Sha256::digest(self.0.verifying_key().to_bytes());
        digest.iter().map(|b| format!("{b:02x}")).collect()
    }

    /// Signs `message`, base64url-unpadded. The one signing entry point.
    pub fn sign_b64(&self, message: &[u8]) -> String {
        B64.encode(self.0.sign(message).to_bytes())
    }
}

/// Bytes signed for `DeviceEnrollRequest.proof`: `pairing_token || sub`.
///
/// Concatenated without a separator because that is what the contract says;
/// kept in a named function so the one place to change is here if the server
/// says otherwise (handoff assumption A-2).
pub fn enroll_proof_payload(pairing_token: &str, sub: &str) -> Vec<u8> {
    let mut payload = Vec::with_capacity(pairing_token.len() + sub.len());
    payload.extend_from_slice(pairing_token.as_bytes());
    payload.extend_from_slice(sub.as_bytes());
    payload
}

/// Bytes the machine's OLD key signs to leave the person it was linked to (#3346):
/// possession of that key is what allows retiring the old link. Bound to this enrolment —
/// its token, its person and the key that takes over.
pub fn replace_proof_payload(pairing_token: &str, sub: &str, new_pubkey: &str) -> Vec<u8> {
    ["replace", pairing_token, sub, new_pubkey]
        .join("\n")
        .into_bytes()
}

/// Pulls the `code` out of a `rai-cowork://pair?code=…` deep link.
///
/// Refuses any other scheme or path: a deep link is attacker-supplied input (any
/// web page can navigate to a custom scheme), so it may only ever carry a
/// pairing code — never a URL this host would then dial.
pub fn pairing_code_from_deep_link(raw: &str) -> Result<String, DeviceError> {
    let url = Url::parse(raw).map_err(|e| DeviceError::PairingLink(format!("parse:{e}")))?;
    if url.scheme() != "rai-cowork" {
        return Err(DeviceError::PairingLink(format!("scheme:{}", url.scheme())));
    }
    // `rai-cowork://pair?code=…` parses with "pair" as the HOST, not the path.
    let target = url.host_str().unwrap_or(url.path().trim_start_matches('/'));
    if target != "pair" {
        return Err(DeviceError::PairingLink(format!("action:{target}")));
    }
    let code = url
        .query_pairs()
        .find(|(key, _)| key == "code")
        .map(|(_, value)| value.to_string())
        .ok_or_else(|| DeviceError::PairingLink("code_missing".into()))?;
    if code.is_empty() {
        return Err(DeviceError::PairingLink("code_empty".into()));
    }
    Ok(code)
}

/// What this machine reports about itself at enrolment. Advisory only — the
/// server does not trust it, it is for the device list in the portal.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct OsInfo {
    pub os: String,
    pub ver: String,
    pub arch: String,
    pub app_version: String,
}

impl OsInfo {
    pub fn current(app_version: &str) -> Self {
        Self {
            os: std::env::consts::OS.to_string(),
            // A precise OS build needs a platform call per OS; the family plus
            // the architecture is what the device list shows, and reporting
            // "unknown" is honest rather than inventing a version.
            ver: "unknown".to_string(),
            arch: std::env::consts::ARCH.to_string(),
            app_version: app_version.to_string(),
        }
    }
}

/// A suggested display name for this machine: the name its owner knows it by when
/// the OS gives one, otherwise something a person can still recognise. Read once.
pub fn suggested_display_name() -> String {
    static NAME: std::sync::OnceLock<String> = std::sync::OnceLock::new();
    NAME.get_or_init(read_display_name).clone()
}

/// The name in System Settings. An app opened from the Dock inherits no shell
/// variables, so without this every Mac was called the same.
#[cfg(target_os = "macos")]
fn computer_name() -> Option<String> {
    let out = std::process::Command::new("/usr/sbin/scutil")
        .args(["--get", "ComputerName"])
        .output()
        .ok()?;
    let name = String::from_utf8(out.stdout).ok()?.trim().to_string();
    (out.status.success() && !name.is_empty()).then(|| name.chars().take(64).collect())
}

fn read_display_name() -> String {
    #[cfg(target_os = "macos")]
    if let Some(name) = computer_name() {
        return name;
    }
    // `hostname` is not in std; these are the variables the shells set.
    for key in ["HOST", "HOSTNAME", "COMPUTERNAME"] {
        if let Ok(value) = std::env::var(key) {
            let trimmed = value.trim();
            if !trimmed.is_empty() {
                return trimmed.chars().take(64).collect();
            }
        }
    }
    format!("Máy {}", std::env::consts::OS)
}

/// The enrolment result this host keeps: everything needed to dial the gateway
/// and to verify a policy pack, and nothing else.
#[derive(Debug, Clone)]
pub struct DeviceLink {
    pub device_id: String,
    pub status: String,
    pub approved_caps: Vec<String>,
    pub credential: Secret,
    pub credential_kid: String,
    pub expires_at: String,
    pub gateway_url: Url,
    pub server_signing_key: VerifyingKey,
    /// The person this machine was enrolled for — the identity signed into the
    /// enrolment proof and the one a policy pack's `scope.user_sub` names. Kept
    /// with the link so a pack that arrives before the session is restored (the
    /// channel needs only the device credential) is still checked against the
    /// right owner. `None` only for links stored before this field existed.
    pub owner: Option<String>,
}

impl DeviceLink {
    /// Parses a `DeviceEnrollResponse`, refusing anything that does not match
    /// the contract instead of filling in defaults.
    pub fn from_enroll_response(
        value: &serde_json::Value,
        core_host: &str,
    ) -> Result<Self, DeviceError> {
        let object = value
            .as_object()
            .ok_or_else(|| DeviceError::Response("not_object".into()))?;
        let text = |key: &str| -> Result<String, DeviceError> {
            object
                .get(key)
                .and_then(|v| v.as_str())
                .map(str::to_string)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| DeviceError::Response(format!("{key}_missing")))
        };
        let device_id = text("device_id")?;
        let gateway_url = validate_gateway_url(&text("gateway_url")?, core_host)?;
        let server_signing_key = parse_verifying_key(&text("server_signing_pubkey")?)?;
        let approved_caps = object
            .get("approved_caps")
            .and_then(|v| v.as_array())
            .map(|items| {
                items
                    .iter()
                    .filter_map(|v| v.as_str().map(str::to_string))
                    .collect()
            })
            .unwrap_or_default();
        Ok(Self {
            device_id,
            status: text("status")?,
            approved_caps,
            credential: Secret::new(text("device_credential")?),
            credential_kid: text("credential_kid")?,
            expires_at: text("expires_at")?,
            gateway_url,
            server_signing_key,
            owner: None,
        })
    }

    /// `true` once the machine may take work (`DeviceStatus` = `active`).
    pub fn is_active(&self) -> bool {
        self.status == "active"
    }
}

/// Decodes a base64url raw Ed25519 public key.
pub fn parse_verifying_key(raw: &str) -> Result<VerifyingKey, DeviceError> {
    let bytes = B64
        .decode(raw)
        .map_err(|_| DeviceError::Response("server_signing_pubkey_not_base64url".into()))?;
    let bytes: [u8; 32] = bytes
        .try_into()
        .map_err(|_| DeviceError::Response("server_signing_pubkey_length".into()))?;
    VerifyingKey::from_bytes(&bytes)
        .map_err(|_| DeviceError::Response("server_signing_pubkey_not_a_point".into()))
}

/// Checks a `gateway_url` before this host will dial it with a signing key.
///
/// Two rules, both deliberate:
///
/// * **`wss://` only** (or `ws://` on the loopback for a local dev gateway) —
///   the same posture `HostConfig::new` applies to the core.
/// * **Same host as the configured core.** The URL arrives from the server, and
///   the host answers a challenge on it by *signing* with the device key. A
///   compromised or mis-configured core could otherwise point the machine at a
///   gateway of someone else's choosing and collect signatures from it.
pub fn validate_gateway_url(raw: &str, core_host: &str) -> Result<Url, DeviceError> {
    let url = Url::parse(raw).map_err(|e| DeviceError::Gateway(format!("parse:{e}")))?;
    let host = url
        .host_str()
        .ok_or_else(|| DeviceError::Gateway("no_host".into()))?
        .to_string();
    let loopback = matches!(host.as_str(), "127.0.0.1" | "localhost" | "[::1]");
    match url.scheme() {
        "wss" => {}
        "ws" if loopback => {}
        scheme => return Err(DeviceError::Gateway(format!("scheme:{scheme}"))),
    }
    if host != core_host {
        return Err(DeviceError::Gateway(format!("host:{host}")));
    }
    Ok(url)
}

/// Turns a validated `wss://` URL into the `https://` URL the host's HTTP client
/// upgrades, so the WebSocket inherits the one TLS posture in `http.rs` instead
/// of a second client policy.
pub fn upgrade_scheme(url: &Url) -> Result<Url, HttpError> {
    let mut http = url.clone();
    let scheme = match url.scheme() {
        "wss" => "https",
        "ws" => "http",
        other => return Err(HttpError::Insecure(format!("{other}://"))),
    };
    http.set_scheme(scheme)
        .map_err(|()| HttpError::Config("gateway_scheme".into()))?;
    Ok(http)
}

/// The URL the channel is opened on: the gateway URL as an `https`/`http` upgrade
/// request, carrying `?device_id=` — the gateway's `ConnectParams.device_id` is a
/// REQUIRED query field (`services/edge-gateway/src/app.rs`), and without it every
/// dial is refused with 400 before the credential is even looked at. Any
/// `device_id` already on the URL is replaced, never duplicated.
pub fn channel_url(gateway: &Url, device_id: &str) -> Result<Url, HttpError> {
    let mut url = upgrade_scheme(gateway)?;
    let kept: Vec<(String, String)> = url
        .query_pairs()
        .filter(|(key, _)| key != "device_id")
        .map(|(k, v)| (k.into_owned(), v.into_owned()))
        .collect();
    {
        let mut query = url.query_pairs_mut();
        query.clear();
        for (key, value) in &kept {
            query.append_pair(key, value);
        }
        query.append_pair("device_id", device_id);
    }
    Ok(url)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::keychain::MemorySecretStore;

    #[test]
    fn a_key_is_minted_once_and_reused_afterwards() {
        // RED when load_or_create stops persisting: every launch would enrol the
        // machine again as a brand-new device.
        let store = MemorySecretStore::default();
        let first = DeviceKey::load_or_create(&store).expect("mint");
        let second = DeviceKey::load_or_create(&store).expect("reuse");
        assert_eq!(first.public_b64(), second.public_b64());
        assert_eq!(first.fingerprint(), second.fingerprint());
    }

    #[test]
    fn two_machines_do_not_share_an_identity() {
        let a = DeviceKey::load_or_create(&MemorySecretStore::default()).unwrap();
        let b = DeviceKey::load_or_create(&MemorySecretStore::default()).unwrap();
        assert_ne!(a.public_b64(), b.public_b64());
    }

    #[test]
    fn loading_an_unlinked_machine_names_the_reason() {
        let err = DeviceKey::load(&MemorySecretStore::default()).expect_err("nothing stored");
        assert_eq!(err.code(), "device_not_linked");
    }

    #[test]
    fn a_corrupt_stored_key_is_refused_not_silently_replaced() {
        // Silently minting a new key here would orphan the server-side
        // registration and the machine would stop receiving work with no reason.
        for bad in ["not base64!!", "c2hvcnQ"] {
            let store = MemorySecretStore::with_value(Secret::new(bad));
            let err = DeviceKey::load(&store).expect_err("corrupt key must fail loud");
            assert_eq!(err.code(), "device_key_corrupt");
        }
    }

    #[test]
    fn the_public_key_is_base64url_raw_32_bytes() {
        let key = DeviceKey::load_or_create(&MemorySecretStore::default()).unwrap();
        let decoded = B64.decode(key.public_b64()).expect("base64url");
        assert_eq!(decoded.len(), 32);
        assert!(!key.public_b64().contains('='), "unpadded");
        assert_eq!(key.fingerprint().len(), 64);
    }

    #[test]
    fn a_signature_verifies_against_the_public_key_and_nothing_else() {
        let key = DeviceKey::load_or_create(&MemorySecretStore::default()).unwrap();
        let message = enroll_proof_payload("pair-token-1", "sub-abc");
        assert_eq!(message, b"pair-token-1sub-abc");

        let signature = ed25519_dalek::Signature::from_bytes(
            &B64.decode(key.sign_b64(&message))
                .unwrap()
                .try_into()
                .unwrap(),
        );
        let public = parse_verifying_key(&key.public_b64()).unwrap();
        public
            .verify_strict(&message, &signature)
            .expect("the device's own signature must verify");
        assert!(
            public.verify_strict(b"other message", &signature).is_err(),
            "a signature must not verify over different bytes"
        );
    }

    #[test]
    fn debug_prints_the_fingerprint_never_the_key() {
        let store = MemorySecretStore::default();
        let key = DeviceKey::load_or_create(&store).unwrap();
        let stored = store.load().unwrap().unwrap().expose().to_string();
        let rendered = format!("{key:?}");
        assert!(!rendered.contains(&stored), "{rendered}");
        assert!(rendered.contains(&key.fingerprint()));
    }

    #[test]
    fn a_pairing_deep_link_yields_only_a_code() {
        assert_eq!(
            pairing_code_from_deep_link("rai-cowork://pair?code=ABC123").unwrap(),
            "ABC123"
        );
        for hostile in [
            // Another scheme: any web page can navigate to one.
            "https://evil.example/pair?code=x",
            // Another action on our own scheme.
            "rai-cowork://open?code=x",
            // No code at all.
            "rai-cowork://pair",
            "rai-cowork://pair?code=",
            "not a url",
        ] {
            let err = pairing_code_from_deep_link(hostile)
                .expect_err(&format!("{hostile:?} must be refused"));
            assert_eq!(err.code(), "pairing_link_invalid");
        }
    }

    #[test]
    fn the_channel_url_carries_the_device_id_the_gateway_requires() {
        let wss = Url::parse("wss://agentos.test:8443/edge/connect").unwrap();
        let url = channel_url(&wss, "dev_21dede0f7d737481").unwrap();
        assert_eq!(
            url.as_str(),
            "https://agentos.test:8443/edge/connect?device_id=dev_21dede0f7d737481"
        );
        let stale = Url::parse("wss://agentos.test:8443/edge/connect?device_id=old&x=1").unwrap();
        assert_eq!(
            channel_url(&stale, "dev_new").unwrap().query(),
            Some("x=1&device_id=dev_new")
        );
    }

    #[test]
    fn the_gateway_url_must_be_wss_on_the_core_host() {
        let ok = validate_gateway_url("wss://agentos.test:8443/edge/connect", "agentos.test")
            .expect("the sandbox gateway");
        assert_eq!(ok.path(), "/edge/connect");
        assert_eq!(ok.port(), Some(8443));

        // A local dev gateway may be plain ws on the loopback only.
        assert!(validate_gateway_url("ws://127.0.0.1:8080/edge/connect", "127.0.0.1").is_ok());

        for (raw, why) in [
            (
                "https://agentos.test/edge/connect",
                "not a websocket scheme",
            ),
            (
                "ws://agentos.test:8443/edge/connect",
                "plain ws off loopback",
            ),
            ("wss://evil.example/edge/connect", "another host"),
            ("wss://agentos.test.attacker.tld/edge", "suffix near-miss"),
        ] {
            let err = validate_gateway_url(raw, "agentos.test")
                .expect_err(&format!("{raw} must be refused: {why}"));
            assert_eq!(err.code(), "gateway_url_rejected");
        }
    }

    #[test]
    fn the_websocket_upgrade_keeps_host_path_and_port() {
        // RED when the scheme swap is done by string surgery: the host's HTTP
        // client (and with it the single TLS posture + DNS pin) is selected by
        // the URL, so losing the host or port here would silently bypass it.
        let wss = Url::parse("wss://agentos.test:8443/edge/connect").unwrap();
        let http = upgrade_scheme(&wss).unwrap();
        assert_eq!(http.as_str(), "https://agentos.test:8443/edge/connect");
        let ws = Url::parse("ws://127.0.0.1:8080/edge/connect").unwrap();
        assert_eq!(
            upgrade_scheme(&ws).unwrap().as_str(),
            "http://127.0.0.1:8080/edge/connect"
        );
    }

    #[test]
    fn an_enroll_response_is_parsed_field_for_field() {
        let key = DeviceKey::load_or_create(&MemorySecretStore::default()).unwrap();
        let body = serde_json::json!({
            "device_id": "dev_7c4ab9e1",
            "status": "active",
            "approved_caps": ["replay_web", "file.read"],
            "device_credential": "eyJhbGciOiJFZERTQSJ9.payload.sig",
            "credential_kid": "kid-1",
            "expires_at": "2026-10-18T03:21:00Z",
            "gateway_url": "wss://agentos.test:8443/edge/connect",
            "server_signing_pubkey": key.public_b64(),
        });
        let link = DeviceLink::from_enroll_response(&body, "agentos.test").expect("parse");
        assert_eq!(link.device_id, "dev_7c4ab9e1");
        assert!(link.is_active());
        assert_eq!(link.approved_caps, vec!["replay_web", "file.read"]);
        assert_eq!(link.credential_kid, "kid-1");
        assert_eq!(link.gateway_url.scheme(), "wss");
        // The credential is a Secret, so a stray log line cannot print it.
        assert!(!format!("{:?}", link.credential).contains("payload"));
    }

    #[test]
    fn a_missing_or_hostile_enroll_field_fails_loud() {
        let base = serde_json::json!({
            "device_id": "dev_7c4ab9e1",
            "status": "active",
            "device_credential": "cred",
            "credential_kid": "kid-1",
            "expires_at": "2026-10-18T03:21:00Z",
            "gateway_url": "wss://agentos.test:8443/edge/connect",
            "server_signing_pubkey": "AAAA",
        });
        // A key that is not a valid Ed25519 point must not be accepted: every
        // policy pack would then fail verification for a confusing reason.
        let err = DeviceLink::from_enroll_response(&base, "agentos.test").unwrap_err();
        assert_eq!(err.code(), "enroll_response_invalid");

        for missing in ["device_id", "status", "device_credential", "credential_kid"] {
            let mut body = base.clone();
            body.as_object_mut().unwrap().remove(missing);
            let err = DeviceLink::from_enroll_response(&body, "agentos.test").unwrap_err();
            assert_eq!(err.code(), "enroll_response_invalid", "{missing}");
        }

        // A gateway on another host is refused even when everything else is fine.
        let mut elsewhere = base.clone();
        elsewhere["gateway_url"] = serde_json::json!("wss://evil.example/edge/connect");
        assert_eq!(
            DeviceLink::from_enroll_response(&elsewhere, "agentos.test")
                .unwrap_err()
                .code(),
            "gateway_url_rejected"
        );
    }

    #[test]
    fn os_info_reports_this_machine_without_inventing_a_version() {
        let info = OsInfo::current("0.1.8");
        assert_eq!(info.os, std::env::consts::OS);
        assert_eq!(info.arch, std::env::consts::ARCH);
        assert_eq!(info.app_version, "0.1.8");
        let json = serde_json::to_string(&info).unwrap();
        assert!(json.contains("\"app_version\":\"0.1.8\""), "{json}");
    }

    #[test]
    fn a_display_name_is_always_offered() {
        let name = suggested_display_name();
        assert!(!name.is_empty());
        assert!(name.chars().count() <= 64);
    }
}
