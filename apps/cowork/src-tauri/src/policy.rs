//! The signed rulebook this machine enforces — and why it believes it.
//!
//! The server owns and signs a policy pack; this host verifies it against the
//! key pinned at enrolment (`DeviceEnrollResponse.server_signing_pubkey`) and
//! only then applies it. Everything here **fails closed**: a bad signature, an
//! expired pack, a `policy_version` that moved backwards, or a scope that is not
//! this machine leaves the host with no pack, and with no pack every job is
//! denied (`contracts/schemas/policy-pack.schema.json`).
//!
//! Three details that are easy to get subtly wrong, so they are named functions
//! with tests rather than inline code:
//!
//! * [`canonical_json`] — the signature covers the pack *without* its
//!   `signature` member, serialised canonically. Both sides must agree
//!   byte-for-byte or verification fails for the wrong reason, which is the
//!   worst kind of security bug: it looks like tampering. The form here is
//!   sorted keys, no whitespace, non-ASCII kept as UTF-8 — i.e. exactly
//!   Python's `json.dumps(pack, sort_keys=True, separators=(",", ":"),
//!   ensure_ascii=False)` (handoff assumption A-3).
//! * [`PolicyState::apply`] — monotonic version per scope, so a replayed older
//!   pack cannot loosen the rules; the SAME version re-offered with identical
//!   signed bytes is a no-op, and with different bytes is an equivocation.
//! * [`PolicyState::current`] — returns `None` once the pack has expired, even
//!   though it verified when it arrived. There is no grace period: a machine
//!   that cannot refresh its policy stops acting rather than acting on stale
//!   rules.

use base64::Engine as _;
use chrono::{DateTime, Utc};
use ed25519_dalek::{Signature, VerifyingKey};

use crate::contracts::PolicyPack;
use crate::device::B64;

/// Why a pack was refused. These strings are also what a denied job reports as
/// its `degrade_reason`, so they are stable.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum PolicyError {
    /// Did not match `policy-pack.schema.json`.
    #[error("policy_invalid:shape:{0}")]
    Shape(String),
    /// Signature missing, malformed, or not made by the pinned key.
    #[error("policy_invalid:signature:{0}")]
    Signature(String),
    /// `expires_at` is in the past.
    #[error("policy_invalid:expired")]
    Expired,
    /// A `policy_version` below the one already held.
    #[error("policy_invalid:rollback:{held}>{offered}")]
    Rollback { held: u64, offered: u64 },
    /// The pack is scoped to another user or another machine.
    #[error("policy_invalid:scope:{0}")]
    Scope(String),
    /// A pack at the version already held whose content differs from the held
    /// one: two different rulebooks were signed under one version. Both cannot
    /// be the server's truth, so neither the new one nor a silent "same
    /// version, ignore" is acceptable — it is refused and said out loud (D-7).
    #[error("policy_invalid:equivocation:{version}")]
    Equivocation { version: u64 },
}

/// What [`PolicyState::apply`] did with a pack that verified.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Applied {
    /// A newer version is now in force.
    Installed(u64),
    /// The pack already in force, offered again (every `hello` re-sends it):
    /// nothing changed and nothing is wrong.
    Unchanged(u64),
}

impl Applied {
    /// The version in force after the call.
    pub fn version(self) -> u64 {
        match self {
            Self::Installed(version) | Self::Unchanged(version) => version,
        }
    }
}

impl PolicyError {
    /// The single `degrade_reason` every policy failure reports, so a person
    /// resolving a shift sees one cause rather than five spellings of it.
    pub const DEGRADE_REASON: &'static str = "policy_invalid";

    pub fn code(&self) -> &'static str {
        Self::DEGRADE_REASON
    }
}

/// Serialises `value` in the canonical form the signature covers.
///
/// Object members are emitted in sorted key order, with no insignificant
/// whitespace; strings keep their UTF-8 (no `\uXXXX` escaping of non-ASCII), so
/// a Vietnamese folder name in a grant does not change the bytes depending on
/// which language wrote the pack. `serde_json::Value` already stores objects in
/// a `BTreeMap` (default features), which gives the sort for free — but the sort
/// is asserted by a test rather than assumed from a feature flag.
pub fn canonical_json(value: &serde_json::Value) -> String {
    match value {
        serde_json::Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            let body: Vec<String> = keys
                .into_iter()
                .map(|key| {
                    format!(
                        "{}:{}",
                        serde_json::Value::String(key.clone()),
                        canonical_json(&map[key])
                    )
                })
                .collect();
            format!("{{{}}}", body.join(","))
        }
        serde_json::Value::Array(items) => {
            let body: Vec<String> = items.iter().map(canonical_json).collect();
            format!("[{}]", body.join(","))
        }
        // Scalars: `to_string` on a Value is already the compact JSON form, and
        // serde_json does not escape non-ASCII.
        other => other.to_string(),
    }
}

/// The bytes a pack's signature is made over: the pack with `signature` removed,
/// canonically serialised.
pub fn signing_payload(pack: &serde_json::Value) -> Result<Vec<u8>, PolicyError> {
    let mut copy = pack
        .as_object()
        .ok_or_else(|| PolicyError::Shape("not_object".into()))?
        .clone();
    copy.remove("signature");
    Ok(canonical_json(&serde_json::Value::Object(copy)).into_bytes())
}

/// Parses and verifies a pack. The only way to obtain a [`PolicyPack`] this host
/// will act on.
pub fn verify_pack(
    raw: &serde_json::Value,
    server_key: &VerifyingKey,
    now: DateTime<Utc>,
) -> Result<PolicyPack, PolicyError> {
    // Shape first: the generated type enforces the schema (closed objects,
    // patterns, enums), so a malformed pack never reaches the crypto.
    let pack: PolicyPack = serde_json::from_value(raw.clone())
        .map_err(|e| PolicyError::Shape(first_line(&e.to_string())))?;

    let signature_b64 = pack.signature.sig.as_str();
    let bytes = B64
        .decode(signature_b64)
        .map_err(|_| PolicyError::Signature("not_base64url".into()))?;
    let bytes: [u8; 64] = bytes
        .try_into()
        .map_err(|_| PolicyError::Signature("length".into()))?;
    let signature = Signature::from_bytes(&bytes);

    server_key
        .verify_strict(&signing_payload(raw)?, &signature)
        .map_err(|_| PolicyError::Signature("not_signed_by_pinned_key".into()))?;

    if pack.expires_at <= now {
        return Err(PolicyError::Expired);
    }
    Ok(pack)
}

/// The pack currently in force, with the rules about replacing it.
#[derive(Debug, Default)]
pub struct PolicyState {
    held: Option<PolicyPack>,
    /// The signed bytes ([`signing_payload`]) of the held pack, so a re-offer of
    /// the same version can be told apart from a different pack at that version.
    held_payload: Vec<u8>,
}

impl PolicyState {
    pub fn new() -> Self {
        Self::default()
    }

    /// Verifies and installs a pack.
    ///
    /// `device_id` and `user_sub` are this machine's own identity: a pack scoped
    /// to someone else is refused rather than applied "because it arrived on our
    /// socket". A tenant-wide pack (both scope members null) applies to us.
    pub fn apply(
        &mut self,
        raw: &serde_json::Value,
        server_key: &VerifyingKey,
        device_id: &str,
        user_sub: Option<&str>,
        now: DateTime<Utc>,
    ) -> Result<Applied, PolicyError> {
        let pack = verify_pack(raw, server_key, now)?;

        if let Some(scoped) = pack.scope.device_id.as_ref() {
            if scoped.as_str() != device_id {
                return Err(PolicyError::Scope("device".into()));
            }
        }
        if let Some(scoped) = pack.scope.user_sub.as_deref() {
            if Some(scoped) != user_sub {
                return Err(PolicyError::Scope("user".into()));
            }
        }

        // The bytes the signature covers — over the RAW value as received, the
        // same bytes `verify_pack` just checked (B-7).
        let payload = signing_payload(raw)?;
        let offered = pack.policy_version.get();
        if let Some(held) = self.held.as_ref() {
            let current = held.policy_version.get();
            if offered < current {
                return Err(PolicyError::Rollback {
                    held: current,
                    offered,
                });
            }
            if offered == current {
                // Every `hello` re-sends the pack in force, so the same version
                // arriving again is ordinary. The same version with DIFFERENT
                // signed content is not: refused, and the held pack stays.
                return if payload == self.held_payload {
                    Ok(Applied::Unchanged(offered))
                } else {
                    Err(PolicyError::Equivocation { version: offered })
                };
            }
        }
        self.held = Some(pack);
        self.held_payload = payload;
        Ok(Applied::Installed(offered))
    }

    /// The pack in force **now**, or `None` when there is none or it has lapsed.
    pub fn current(&self, now: DateTime<Utc>) -> Option<&PolicyPack> {
        self.held.as_ref().filter(|pack| pack.expires_at > now)
    }

    /// Version of the held pack, for the status card. `None` when unpolicied.
    pub fn version(&self) -> Option<u64> {
        self.held.as_ref().map(|p| p.policy_version.get())
    }

    /// Drops the pack — used on revocation, so a revoked machine denies
    /// everything instead of running on the rules it last held.
    pub fn forget(&mut self) {
        self.held = None;
        self.held_payload.clear();
    }
}

/// First line of a serde error, so a log line stays one line.
fn first_line(message: &str) -> String {
    message.lines().next().unwrap_or("invalid").to_string()
}

#[cfg(test)]
pub(crate) mod fixtures {
    //! A signed pack, built the way the server will build it. Shared with the
    //! enforcer's tests so both sides exercise one shape.
    use super::*;
    use ed25519_dalek::{Signer as _, SigningKey};

    pub fn signing_key() -> SigningKey {
        SigningKey::from_bytes(&[7u8; 32])
    }

    /// An unsigned pack body with sane defaults; mutate before signing.
    pub fn pack_body(version: u64, expires: &str) -> serde_json::Value {
        serde_json::json!({
            "policy_version": version,
            "issued_at": "2026-10-17T00:00:00Z",
            "expires_at": expires,
            "tenant_id": "fptshop",
            "scope": { "user_sub": null, "device_id": null },
            "grants": [],
            "allowlist": { "origins": [], "apps": [] },
            "max_level": 2,
            "approval": { "write_effects": "ask" },
            "rules": [],
        })
    }

    /// Signs `body` with [`signing_key`], returning the pack as it arrives.
    pub fn sign(body: &serde_json::Value) -> serde_json::Value {
        let mut signed = body.clone();
        let payload = signing_payload(body).expect("payload");
        let sig = signing_key().sign(&payload);
        signed["signature"] = serde_json::json!({
            "alg": "Ed25519",
            "kid": "edge-1",
            "sig": B64.encode(sig.to_bytes()),
        });
        signed
    }

    pub fn now() -> DateTime<Utc> {
        "2026-10-17T06:00:00Z".parse().expect("fixed clock")
    }

    pub fn far_future() -> &'static str {
        "2026-12-31T00:00:00Z"
    }
}

#[cfg(test)]
mod tests {
    use super::fixtures::*;
    use super::*;

    #[test]
    fn canonical_json_sorts_keys_and_drops_whitespace() {
        let value = serde_json::json!({ "b": 1, "a": { "d": [3, 2], "c": true } });
        assert_eq!(
            canonical_json(&value),
            r#"{"a":{"c":true,"d":[3,2]},"b":1}"#
        );
    }

    #[test]
    fn canonical_json_keeps_utf8_and_matches_pythons_form() {
        // A Vietnamese folder name in a grant must produce the same bytes on
        // both sides: `ensure_ascii=False` on the Python side, no \uXXXX here.
        let value = serde_json::json!({ "root": "/Users/an/Tài liệu" });
        let rendered = canonical_json(&value);
        assert_eq!(rendered, "{\"root\":\"/Users/an/Tài liệu\"}");
        assert!(!rendered.contains("\\u"), "{rendered}");
    }

    #[test]
    fn the_signature_covers_the_pack_without_its_signature_member() {
        let body = pack_body(1, far_future());
        let signed = sign(&body);
        // RED when `signature` stops being removed: the server signs the body,
        // so including the member would make every pack look tampered with.
        assert_eq!(
            signing_payload(&signed).unwrap(),
            signing_payload(&body).unwrap()
        );
        assert!(
            !String::from_utf8(signing_payload(&signed).unwrap())
                .unwrap()
                .contains("\"signature\"")
        );
    }

    #[test]
    fn a_pack_signed_by_the_pinned_key_verifies() {
        let pack = verify_pack(
            &sign(&pack_body(3, far_future())),
            &signing_key().verifying_key(),
            now(),
        )
        .expect("a well-signed pack");
        assert_eq!(pack.policy_version.get(), 3);
        assert_eq!(pack.tenant_id.as_str(), "fptshop");
    }

    #[test]
    fn a_pack_re_serialised_through_the_typed_struct_no_longer_matches_its_signature() {
        // B-7, why the host must verify the RAW frame value. The generated
        // `PolicyPackScope` skips `None` members when serialising, so a tenant-
        // wide pack (`"scope": {"user_sub": null, "device_id": null}`) comes
        // back as `"scope": {}` — different bytes, so a perfectly authentic
        // pack "fails" its signature. `edge::Inbound::policy_pack` hands the
        // channel the value as received for exactly this reason.
        let signed = sign(&pack_body(1, far_future()));
        let key = signing_key().verifying_key();
        assert!(verify_pack(&signed, &key, now()).is_ok());
        let typed: PolicyPack = serde_json::from_value(signed).unwrap();
        let reserialised = serde_json::to_value(&typed).unwrap();
        assert_eq!(reserialised["scope"], serde_json::json!({}));
        assert!(verify_pack(&reserialised, &key, now()).is_err());
    }

    #[test]
    fn a_pack_signed_by_another_key_is_refused() {
        let other = ed25519_dalek::SigningKey::from_bytes(&[9u8; 32]);
        let err = verify_pack(
            &sign(&pack_body(1, far_future())),
            &other.verifying_key(),
            now(),
        )
        .expect_err("another key must not pass");
        assert_eq!(err.code(), "policy_invalid");
        assert!(err.to_string().contains("not_signed_by_pinned_key"));
    }

    #[test]
    fn one_changed_byte_invalidates_the_signature() {
        // The whole point of signing: a widened grant that the server did not
        // authorise must not apply.
        let mut tampered = sign(&pack_body(1, far_future()));
        tampered["max_level"] = serde_json::json!(5);
        let err = verify_pack(&tampered, &signing_key().verifying_key(), now()).unwrap_err();
        assert!(err.to_string().contains("signature"), "{err}");
    }

    #[test]
    fn an_expired_pack_is_refused_even_though_it_is_authentic() {
        let err = verify_pack(
            &sign(&pack_body(1, "2026-10-16T00:00:00Z")),
            &signing_key().verifying_key(),
            now(),
        )
        .expect_err("no grace period");
        assert_eq!(err, PolicyError::Expired);
    }

    #[test]
    fn a_malformed_pack_never_reaches_the_crypto() {
        let mut broken = sign(&pack_body(1, far_future()));
        broken.as_object_mut().unwrap().remove("allowlist");
        let err = verify_pack(&broken, &signing_key().verifying_key(), now()).unwrap_err();
        assert!(err.to_string().starts_with("policy_invalid:shape"), "{err}");
    }

    #[test]
    fn an_unknown_member_is_rejected_rather_than_half_applied() {
        let mut extended = pack_body(1, far_future());
        extended["allow_everything"] = serde_json::json!(true);
        let signed = sign(&extended);
        let err = verify_pack(&signed, &signing_key().verifying_key(), now()).unwrap_err();
        assert!(err.to_string().starts_with("policy_invalid:shape"), "{err}");
    }

    #[test]
    fn a_state_with_no_pack_has_nothing_in_force() {
        let state = PolicyState::new();
        assert!(state.current(now()).is_none());
        assert_eq!(state.version(), None);
    }

    #[test]
    fn versions_must_move_forward() {
        let mut state = PolicyState::new();
        let key = signing_key().verifying_key();
        assert_eq!(
            state
                .apply(
                    &sign(&pack_body(4, far_future())),
                    &key,
                    "dev_1",
                    None,
                    now()
                )
                .unwrap(),
            Applied::Installed(4)
        );
        // RED when the monotonic check is dropped: replaying an older pack would
        // roll the rules back to a looser state.
        for replayed in [3, 1] {
            let err = state
                .apply(
                    &sign(&pack_body(replayed, far_future())),
                    &key,
                    "dev_1",
                    None,
                    now(),
                )
                .expect_err("a pack below the held version must be refused");
            assert!(
                matches!(err, PolicyError::Rollback { held: 4, .. }),
                "{err}"
            );
        }
        assert_eq!(state.version(), Some(4));
        assert_eq!(
            state
                .apply(
                    &sign(&pack_body(5, far_future())),
                    &key,
                    "dev_1",
                    None,
                    now()
                )
                .unwrap(),
            Applied::Installed(5)
        );
    }

    #[test]
    fn the_pack_in_force_offered_again_is_a_quiet_no_op() {
        // D-7. Every `hello` re-sends the pack in force, so on a real machine the
        // same version arrives on every reconnect. RED when "same version" is
        // folded back into Rollback: each reconnect then raised
        // `policy_invalid:rollback` into the status card for a pack that was
        // perfectly fine.
        let mut state = PolicyState::new();
        let key = signing_key().verifying_key();
        let pack = sign(&pack_body(7, far_future()));
        assert_eq!(
            state.apply(&pack, &key, "dev_1", None, now()).unwrap(),
            Applied::Installed(7)
        );
        assert_eq!(
            state.apply(&pack, &key, "dev_1", None, now()).unwrap(),
            Applied::Unchanged(7)
        );
        assert_eq!(state.version(), Some(7));
    }

    #[test]
    fn two_different_packs_under_one_version_are_an_equivocation() {
        // D-7, the other half. RED when "same version" is treated as a no-op
        // without comparing content: a widened pack signed under the version
        // already held would be silently ignored on this machine while the
        // server believes it applied — or, if the comparison were dropped the
        // other way, silently installed without a version bump.
        let mut state = PolicyState::new();
        let key = signing_key().verifying_key();
        state
            .apply(
                &sign(&pack_body(7, far_future())),
                &key,
                "dev_1",
                None,
                now(),
            )
            .unwrap();
        let mut other = pack_body(7, far_future());
        other["max_level"] = serde_json::json!(4);
        let err = state
            .apply(&sign(&other), &key, "dev_1", None, now())
            .expect_err("same version, different content");
        assert_eq!(err, PolicyError::Equivocation { version: 7 });
        assert_eq!(err.code(), "policy_invalid");
        // The held pack is untouched: max_level is still the original 2.
        assert_eq!(state.current(now()).map(|p| p.max_level.0), Some(2));
    }

    #[test]
    fn a_pack_scoped_to_another_machine_or_person_is_refused() {
        let key = signing_key().verifying_key();

        let mut other_device = pack_body(1, far_future());
        other_device["scope"] =
            serde_json::json!({ "device_id": "dev_99999999", "user_sub": null });
        let mut state = PolicyState::new();
        let err = state
            .apply(&sign(&other_device), &key, "dev_7c4ab9e1", None, now())
            .unwrap_err();
        assert_eq!(err, PolicyError::Scope("device".into()));

        let mut other_user = pack_body(1, far_future());
        other_user["scope"] = serde_json::json!({ "device_id": null, "user_sub": "sub-other" });
        let err = state
            .apply(
                &sign(&other_user),
                &key,
                "dev_7c4ab9e1",
                Some("sub-mine"),
                now(),
            )
            .unwrap_err();
        assert_eq!(err, PolicyError::Scope("user".into()));

        // Ours applies.
        let mut mine = pack_body(1, far_future());
        mine["scope"] = serde_json::json!({ "device_id": "dev_7c4ab9e1", "user_sub": "sub-mine" });
        assert!(
            state
                .apply(&sign(&mine), &key, "dev_7c4ab9e1", Some("sub-mine"), now())
                .is_ok()
        );
        // And a tenant-wide pack (both null) applies to everyone.
        assert!(
            state
                .apply(
                    &sign(&pack_body(2, far_future())),
                    &key,
                    "dev_7c4ab9e1",
                    Some("sub-mine"),
                    now()
                )
                .is_ok()
        );
    }

    #[test]
    fn a_held_pack_stops_being_in_force_when_it_lapses() {
        let mut state = PolicyState::new();
        state
            .apply(
                &sign(&pack_body(1, "2026-10-17T07:00:00Z")),
                &signing_key().verifying_key(),
                "dev_1",
                None,
                now(),
            )
            .expect("valid when it arrived");
        assert!(state.current(now()).is_some());
        // One hour later the machine must stop acting, not keep the old rules.
        let later: DateTime<Utc> = "2026-10-17T08:00:00Z".parse().unwrap();
        assert!(state.current(later).is_none());
    }

    #[test]
    fn revocation_forgets_the_rulebook() {
        let mut state = PolicyState::new();
        state
            .apply(
                &sign(&pack_body(1, far_future())),
                &signing_key().verifying_key(),
                "dev_1",
                None,
                now(),
            )
            .unwrap();
        state.forget();
        assert!(state.current(now()).is_none());
        assert_eq!(state.version(), None);
    }
}
