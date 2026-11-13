//! Who is connecting, and does the machine hold the key it enrolled.
//!
//! Two independent checks, and **both** must pass before the socket is accepted
//! (ADR-0066 §3-§4):
//!
//! 1. **A device credential** proves the machine's identity. It is an
//!    **EdDSA-signed JWT** the core minted at enrolment
//!    (`services/runtime/devices/credentials.py`) and the Cowork host presents
//!    as `Authorization: Bearer <device_credential>`
//!    (`apps/cowork/src-tauri/src/edge.rs`). This service verifies it with the
//!    **public** half of the Edge signing key, so a compromised gateway pod can
//!    verify a credential but never mint one — the asymmetry is ADR-0066 §3 and
//!    alternative A7, and the reason the credential is not an HMAC like the
//!    core's legacy WS ticket.
//! 2. **An Ed25519 signature over the server's challenge** proves the machine
//!    holds the private half of the key it enrolled, *now*. A copied credential
//!    is not enough: the private key lives in the machine's OS keychain and
//!    never leaves it.
//!
//! The person is proven **at enrolment**, not here: a credential is only ever
//! minted to a Keycloak-authenticated person who redeemed a single-use pairing
//! token, and it carries their subject in `sub`. The caller compares that
//! subject with `edge_devices.user_sub` — the socket-level half of BYOT.
//!
//! There is deliberately no Keycloak (person) token verifier here: one door
//! takes exactly one kind of credential, and no surface of this service
//! authenticates a person today. The ADR-0066 §4 long-poll fallback, when it is
//! built, re-adds a JWKS verifier together with its
//! `AGENTOS_EDGE_KEYCLOAK_{JWKS_URL,ISSUER,AUDIENCE}` settings (TD-0479).

use base64::Engine;
use base64::engine::general_purpose::{STANDARD_NO_PAD, URL_SAFE, URL_SAFE_NO_PAD};
use ed25519_dalek::{Signature, VerifyingKey};
use jsonwebtoken::{Algorithm, DecodingKey, Validation, decode};
use serde::Deserialize;
use thiserror::Error;

/// Bytes in a raw Ed25519 public key and in a signature.
const PUBKEY_BYTES: usize = 32;
const SIGNATURE_BYTES: usize = 64;

/// Why a connection was refused. Each variant maps to a WebSocket close code at
/// the call site; none of them carries key material or token contents.
#[derive(Debug, Error, PartialEq, Eq)]
pub enum AuthError {
    #[error("the token is missing")]
    TokenMissing,
    #[error("the token could not be verified: {0}")]
    TokenInvalid(String),
    #[error("the token carries no `sub` claim")]
    SubjectMissing,
    /// The OS could not provide entropy for a challenge nonce.
    #[error("no system entropy: {0}")]
    EntropyUnavailable(String),
    #[error("the device key is not a {PUBKEY_BYTES}-byte Ed25519 key")]
    DeviceKeyMalformed,
    #[error("the signature is not {SIGNATURE_BYTES} bytes")]
    SignatureMalformed,
    #[error("the signature does not match the challenge")]
    SignatureMismatch,
    /// The credential verified, but it is for a different machine than the one
    /// this socket claims to be.
    #[error("the credential is for another machine")]
    CredentialDeviceMismatch,
    /// The credential verified, but the core says a different credential is in
    /// force for this machine — it was re-enrolled, or this one was revoked.
    #[error("the credential is no longer the one in force")]
    CredentialSuperseded,
}

/// Claims of a **device credential** — the EdDSA JWT a machine presents.
///
/// Minted by `services/runtime/devices/credentials.py::mint_device_credential`;
/// the field names here are that function's claim names, and
/// `services/tests/test_de_gateway_contract.py` pins the two together.
///
/// `caps` is deliberately NOT read: what a machine may do is re-read from
/// `edge_devices.capabilities` on every lease, so a credential cannot carry an
/// authorisation that outlives the grant it was minted from.
#[derive(Debug, Clone, Deserialize)]
pub struct CredentialClaims {
    /// The owner's subject — compared with `edge_devices.user_sub`.
    pub sub: String,
    /// The machine this credential is for.
    pub device_id: String,
    /// `kid` of THIS issued credential; must equal the device row's
    /// `credential_kid`, which is what makes a re-enrolment or a revocation
    /// take effect immediately instead of at expiry.
    pub jti: String,
    #[serde(default)]
    pub tenant_id: Option<String>,
    /// SHA-256 of the device public key the credential was bound to.
    #[serde(default)]
    pub pubkey_fp: Option<String>,
}

/// Verifies device credentials against the Edge signing **public** key.
///
/// One key, held as a public half only: this process can decide whether a
/// credential is genuine and can never produce one. `iss`/`aud` are pinned, so
/// an EdDSA token minted by the same key for some other purpose cannot be
/// presented here.
#[derive(Clone)]
pub struct CredentialVerifier {
    key: std::sync::Arc<DecodingKey>,
    validation: Validation,
}

impl std::fmt::Debug for CredentialVerifier {
    /// Hand-written: the key must never reach a log line.
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("CredentialVerifier").finish_non_exhaustive()
    }
}

impl CredentialVerifier {
    /// `public_key_b64` is the base64url raw Ed25519 key — the same string the
    /// core returns as `server_signing_pubkey` at enrolment.
    pub fn new(public_key_b64: &str, issuer: &str, audience: &str) -> Result<Self, AuthError> {
        // EdDSA only. The `alg` header is attacker-controlled, so it must never
        // select the verification path (ADR-0066 §3: no HMAC for a device).
        let mut validation = Validation::new(Algorithm::EdDSA);
        validation.set_issuer(&[issuer]);
        validation.set_audience(&[audience]);
        validation.set_required_spec_claims(&["exp", "iss", "sub"]);
        let key = DecodingKey::from_ed_components(public_key_b64.trim())
            .map_err(|error| AuthError::TokenInvalid(error.to_string()))?;
        Ok(Self {
            key: std::sync::Arc::new(key),
            validation,
        })
    }

    /// Verify a credential and return its claims.
    pub fn verify(&self, credential: &str) -> Result<CredentialClaims, AuthError> {
        if credential.trim().is_empty() {
            return Err(AuthError::TokenMissing);
        }
        let data = decode::<CredentialClaims>(credential, &self.key, &self.validation)
            .map_err(|error| AuthError::TokenInvalid(error.to_string()))?;
        if data.claims.sub.trim().is_empty() {
            return Err(AuthError::SubjectMissing);
        }
        Ok(data.claims)
    }
}

/// What the device signs: the nonce, then the lease hint, exactly as the
/// challenge frame carried them.
///
/// Concatenating the two **raw strings** is the contract
/// (`edge-frame.schema.json`: "base64url Ed25519 signature over
/// `nonce || lease_hint`"). Binding the lease hint in is what stops a signature
/// captured from one connection attempt being replayed on another.
pub fn challenge_message(nonce: &str, lease_hint: Option<&str>) -> Vec<u8> {
    let mut message = Vec::with_capacity(nonce.len() + 32);
    message.extend_from_slice(nonce.as_bytes());
    if let Some(hint) = lease_hint {
        message.extend_from_slice(hint.as_bytes());
    }
    message
}

/// Decode base64url (padded or not) and fall back to standard base64.
///
/// Tolerant on the way **in** only: the machine is a separate codebase, and
/// rejecting a key over its padding would be a confusing failure in a security
/// path. What is never tolerant is the length check that follows.
fn decode_b64(value: &str) -> Option<Vec<u8>> {
    let trimmed = value.trim();
    URL_SAFE_NO_PAD
        .decode(trimmed.trim_end_matches('='))
        .or_else(|_| URL_SAFE.decode(trimmed))
        .or_else(|_| STANDARD_NO_PAD.decode(trimmed.trim_end_matches('=')))
        .ok()
}

/// Verify the machine's proof of possession.
///
/// `verify_strict` rather than `verify`: it rejects small-order public keys and
/// other malleability edge cases, which is what you want when the key arrived
/// from outside this process.
pub fn verify_device_signature(
    pubkey_b64: &str,
    signature_b64: &str,
    nonce: &str,
    lease_hint: Option<&str>,
) -> Result<(), AuthError> {
    let key_bytes: [u8; PUBKEY_BYTES] = decode_b64(pubkey_b64)
        .and_then(|raw| raw.try_into().ok())
        .ok_or(AuthError::DeviceKeyMalformed)?;
    let verifying_key =
        VerifyingKey::from_bytes(&key_bytes).map_err(|_| AuthError::DeviceKeyMalformed)?;
    let signature_bytes: [u8; SIGNATURE_BYTES] = decode_b64(signature_b64)
        .and_then(|raw| raw.try_into().ok())
        .ok_or(AuthError::SignatureMalformed)?;
    let signature = Signature::from_bytes(&signature_bytes);
    verifying_key
        .verify_strict(&challenge_message(nonce, lease_hint), &signature)
        .map_err(|_| AuthError::SignatureMismatch)
}

/// A fresh 32-byte base64url nonce.
///
/// `getrandom` reads the OS entropy source; a failure there is not something to
/// paper over with a weaker fallback, so it propagates as an error and the
/// connection is refused.
pub fn mint_nonce() -> Result<String, AuthError> {
    let mut raw = [0u8; 32];
    getrandom::fill(&mut raw).map_err(|error| AuthError::EntropyUnavailable(error.to_string()))?;
    Ok(URL_SAFE_NO_PAD.encode(raw))
}

#[cfg(test)]
mod tests {
    use base64::engine::general_purpose::URL_SAFE_NO_PAD;
    use ed25519_dalek::{Signer, SigningKey};

    use super::*;

    /// A deterministic key pair. Built from fixed bytes rather than an RNG so a
    /// failure is reproducible; this is test material, not a credential.
    fn keypair() -> SigningKey {
        SigningKey::from_bytes(&[7u8; 32])
    }

    fn sign(message: &[u8]) -> (String, String) {
        let key = keypair();
        let signature = key.sign(message);
        (
            URL_SAFE_NO_PAD.encode(key.verifying_key().to_bytes()),
            URL_SAFE_NO_PAD.encode(signature.to_bytes()),
        )
    }

    #[test]
    fn a_signature_over_the_challenge_is_accepted() {
        let message = challenge_message("nonce-0123456789", Some("lease_1"));
        let (pubkey, signature) = sign(&message);

        assert_eq!(
            verify_device_signature(&pubkey, &signature, "nonce-0123456789", Some("lease_1")),
            Ok(())
        );
    }

    /// The point of the challenge: a signature is good for ONE nonce.
    #[test]
    fn a_signature_over_a_different_nonce_is_refused() {
        let (pubkey, signature) = sign(&challenge_message("nonce-0123456789", None));

        assert_eq!(
            verify_device_signature(&pubkey, &signature, "nonce-9876543210", None),
            Err(AuthError::SignatureMismatch)
        );
    }

    /// The point of binding the lease hint: a proof captured from one connection
    /// attempt cannot be replayed on the next one.
    #[test]
    fn a_signature_bound_to_another_connection_attempt_is_refused() {
        let (pubkey, signature) = sign(&challenge_message("nonce-0123456789", Some("lease_1")));

        assert_eq!(
            verify_device_signature(&pubkey, &signature, "nonce-0123456789", Some("lease_2")),
            Err(AuthError::SignatureMismatch)
        );
    }

    #[test]
    fn another_machines_signature_is_refused() {
        let other = SigningKey::from_bytes(&[9u8; 32]);
        let message = challenge_message("nonce-0123456789", None);
        let signature = URL_SAFE_NO_PAD.encode(other.sign(&message).to_bytes());
        let pubkey = URL_SAFE_NO_PAD.encode(keypair().verifying_key().to_bytes());

        assert_eq!(
            verify_device_signature(&pubkey, &signature, "nonce-0123456789", None),
            Err(AuthError::SignatureMismatch)
        );
    }

    #[test]
    fn a_malformed_key_or_signature_is_named_as_such() {
        let message = challenge_message("nonce-0123456789", None);
        let (pubkey, signature) = sign(&message);

        assert_eq!(
            verify_device_signature("not-a-key", &signature, "nonce-0123456789", None),
            Err(AuthError::DeviceKeyMalformed)
        );
        assert_eq!(
            verify_device_signature(&pubkey, "AAAA", "nonce-0123456789", None),
            Err(AuthError::SignatureMalformed)
        );
    }

    /// Padded, unpadded and standard-alphabet spellings of the same key are the
    /// same key — the machine is a separate codebase and should not have to
    /// guess our preference.
    #[test]
    fn a_padded_key_is_the_same_key() {
        let message = challenge_message("nonce-0123456789", None);
        let (pubkey, signature) = sign(&message);
        let padded = format!("{pubkey}=");

        assert_eq!(
            verify_device_signature(&padded, &signature, "nonce-0123456789", None),
            Ok(())
        );
    }

    #[test]
    fn a_nonce_is_long_enough_for_the_contract_and_never_repeats() {
        let first = mint_nonce().expect("the OS must provide entropy");
        let second = mint_nonce().expect("the OS must provide entropy");

        // `EdgeFrameChallenge.nonce` requires at least 16 characters.
        assert!(first.chars().count() >= 16, "{first}");
        assert_ne!(first, second);
    }

    // ── The device credential (ADR-0066 §3) ─────────────────────────────────

    /// The Edge signing key, as a pair. Deterministic test material; the real
    /// private seed lives in a Secret and only the public half ever reaches the
    /// gateway.
    fn edge_key() -> SigningKey {
        SigningKey::from_bytes(&[3u8; 32])
    }

    fn edge_pubkey_b64() -> String {
        URL_SAFE_NO_PAD.encode(edge_key().verifying_key().to_bytes())
    }

    /// Mints a credential the way `devices/credentials.py` does: EdDSA, `kid` in
    /// the header, the claim names the core writes.
    fn mint_credential(claims: serde_json::Value) -> String {
        use jsonwebtoken::{EncodingKey, Header, encode};

        let mut header = Header::new(Algorithm::EdDSA);
        header.kid = Some("edge-1".to_owned());
        // `from_ed_der` takes the PKCS#8 DER the `pkcs8` feature would build;
        // the raw seed in DER wrapper form is what `ed25519-dalek` exposes as
        // `to_bytes`, so wrap it the way RFC 8410 specifies.
        let mut der = vec![
            0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x04, 0x22,
            0x04, 0x20,
        ];
        der.extend_from_slice(&edge_key().to_bytes());
        encode(&header, &claims, &EncodingKey::from_ed_der(&der)).expect("must sign")
    }

    fn credential_claims(overrides: serde_json::Value) -> serde_json::Value {
        let mut claims = serde_json::json!({
            "iss": "agentos-edge",
            "aud": "agentos-edge-gateway",
            "sub": "finance.lead",
            "iat": 1_760_000_000,
            "exp": 4_102_444_800i64,
            "jti": "dck_0123456789abcdef",
            "device_id": "dev_0123456789abcdef",
            "tenant_id": "fptshop",
            "pubkey_fp": "f".repeat(64),
            "caps": ["replay_web"],
        });
        for (key, value) in overrides.as_object().expect("an object").clone() {
            claims[key] = value;
        }
        claims
    }

    fn verifier() -> CredentialVerifier {
        CredentialVerifier::new(&edge_pubkey_b64(), "agentos-edge", "agentos-edge-gateway")
            .expect("the public key must load")
    }

    #[test]
    fn a_credential_the_core_minted_is_accepted_and_names_the_machine() {
        let claims = verifier()
            .verify(&mint_credential(credential_claims(serde_json::json!({}))))
            .expect("a genuine credential must verify");

        assert_eq!(claims.sub, "finance.lead");
        assert_eq!(claims.device_id, "dev_0123456789abcdef");
        assert_eq!(claims.jti, "dck_0123456789abcdef");
    }

    /// The whole point of EdDSA here: a verifier holds only the public key, so
    /// a credential signed by anything else is refused — including one signed by
    /// a key a compromised pod made up.
    #[test]
    fn a_credential_signed_by_another_key_is_refused() {
        use jsonwebtoken::{EncodingKey, Header, encode};

        let other = SigningKey::from_bytes(&[4u8; 32]);
        let mut der = vec![
            0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x04, 0x22,
            0x04, 0x20,
        ];
        der.extend_from_slice(&other.to_bytes());
        let mut header = Header::new(Algorithm::EdDSA);
        header.kid = Some("edge-1".to_owned());
        let forged = encode(
            &header,
            &credential_claims(serde_json::json!({})),
            &EncodingKey::from_ed_der(&der),
        )
        .expect("must sign");

        assert!(matches!(
            verifier().verify(&forged),
            Err(AuthError::TokenInvalid(_))
        ));
    }

    /// `iss`/`aud` are pinned, so an EdDSA token the same key signed for some
    /// other purpose cannot be presented as a device credential.
    #[test]
    fn a_token_for_another_audience_or_issuer_is_not_a_device_credential() {
        for override_claims in [
            serde_json::json!({"aud": "agentos-api"}),
            serde_json::json!({"iss": "keycloak"}),
        ] {
            let token = mint_credential(credential_claims(override_claims.clone()));
            assert!(
                matches!(verifier().verify(&token), Err(AuthError::TokenInvalid(_))),
                "{override_claims} must not verify"
            );
        }
    }

    #[test]
    fn an_expired_credential_is_refused() {
        let token = mint_credential(credential_claims(serde_json::json!({"exp": 1_000_000})));

        assert!(matches!(
            verifier().verify(&token),
            Err(AuthError::TokenInvalid(_))
        ));
    }

    #[test]
    fn an_empty_credential_is_refused_before_any_work() {
        assert_eq!(verifier().verify("  ").err(), Some(AuthError::TokenMissing));
    }

    /// An HS256 token must never be accepted: ADR-0066 alternative A7 — a
    /// symmetric credential lets every verifier mint.
    #[test]
    fn a_symmetric_token_is_refused_whatever_its_header_says() {
        use jsonwebtoken::{EncodingKey, Header, encode};

        let token = encode(
            &Header::new(Algorithm::HS256),
            &credential_claims(serde_json::json!({})),
            &EncodingKey::from_secret(b"shared-secret"),
        )
        .expect("must sign");

        assert!(matches!(
            verifier().verify(&token),
            Err(AuthError::TokenInvalid(_))
        ));
    }
}
