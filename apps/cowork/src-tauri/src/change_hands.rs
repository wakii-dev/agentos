//! A linked machine becomes another person's (#3346: one machine, one person).
//!
//! The person who signed in cannot revoke the old link — it is not theirs. The machine can:
//! it still holds the old key, so the enrolment of the new one carries a proof made with
//! it, and the core retires the old link in the same transaction. The machine starts over
//! with a new key, new rules and no browser profile of the person before.

use crate::device::{self, DeviceKey, DeviceLink, OsInfo};
use crate::ipc::IpcError;
use crate::profiles::ProfileSlot;
#[cfg(test)]
use crate::profiles::ProfileStore;
use crate::runtime::DeviceRuntime;
use crate::supervisor;

/// One link of this machine, from the request to what is left of the one before.
pub struct Linking {
    sub: String,
    replaced: Option<Replaced>,
    /// The browser profiles hold somebody else's sign-ins.
    strangers: bool,
}

/// The link that goes, and the key that comes.
struct Replaced {
    old: DeviceLink,
    old_key: DeviceKey,
    key: DeviceKey,
}

impl Linking {
    /// `sub` links this machine. Nothing is changed yet; a browser window that is in the
    /// way is said now, not after the core took the link.
    pub fn begin(device: &DeviceRuntime, sub: String) -> Result<Self, IpcError> {
        let replaced = match device.link().filter(|_| device.of_another()) {
            Some(old) => Some(Replaced {
                old,
                old_key: device.key()?,
                key: DeviceKey::mint(),
            }),
            None => None,
        };
        let store = device.profile_host().store();
        let strangers =
            replaced.is_some() || store.as_ref().is_some_and(|store| store.of_another(&sub));
        let bridge = device.bridge();
        let open = |key: String| bridge.is_connected_in(&ProfileSlot::Isolated(key));
        if strangers && store.is_some_and(|store| store.keys().into_iter().any(open)) {
            return Err(IpcError::InvalidRequest("profile_in_use".into()));
        }
        Ok(Self {
            sub,
            replaced,
            strangers,
        })
    }

    /// The body of `POST /devices/enroll`. The key is loaded through the runtime, which
    /// owns the store: the command never reaches for a secret store itself.
    pub fn body(
        &self,
        device: &DeviceRuntime,
        pairing_token: &str,
    ) -> Result<serde_json::Value, IpcError> {
        let own = device.key()?;
        let key = self.replaced.as_ref().map_or(&own, |r| &r.key);
        let mut body = serde_json::json!({
            "pairing_token": pairing_token,
            "pubkey_ed25519": key.public_b64(),
            "proof": key.sign_b64(&device::enroll_proof_payload(pairing_token, &self.sub)),
            "os_info": OsInfo::current(env!("CARGO_PKG_VERSION")),
        });
        if let Some(Replaced { old_key, key, .. }) = &self.replaced {
            let payload =
                device::replace_proof_payload(pairing_token, &self.sub, &key.public_b64());
            body["replaces"] = serde_json::json!({
                "pubkey_ed25519": old_key.public_b64(),
                "proof": old_key.sign_b64(&payload),
            });
        }
        Ok(body)
    }

    /// The core took the link: nothing of the one before stays on this machine.
    pub async fn finish(
        self,
        app: &tauri::AppHandle,
        device: &DeviceRuntime,
        mut link: DeviceLink,
    ) -> Result<(), IpcError> {
        if let Some(replaced) = &self.replaced {
            supervisor::stop().await;
            supervisor::wipe_journal(app, &replaced.old.device_id);
        }
        if let Err(err) = self.settle(device) {
            // Still the old link, held: somebody must be there when its owner is back.
            if device.link().is_some() {
                supervisor::spawn(app.clone());
            }
            return Err(err);
        }
        link.owner = Some(self.sub);
        device.adopt(link)?;
        Ok(())
    }

    /// The part of [`Self::finish`] on the device itself. Profiles first: while they
    /// cannot be deleted the machine stays held, and linking again starts over.
    fn settle(&self, device: &DeviceRuntime) -> Result<(), IpcError> {
        let store = device.profile_host().store();
        if let Some(store) = store.as_ref().filter(|_| self.strangers) {
            for key in store.keys() {
                store.delete(&key).map_err(IpcError::Host)?;
            }
        }
        if let Some(replaced) = &self.replaced {
            device.change_hands(&replaced.key)?;
        }
        if let Some(store) = store {
            store.belongs_to(&self.sub);
        }
        Ok(())
    }
}

/// What a machine held for somebody else refuses the person who is signed in.
pub fn refuse_anothers(device: &DeviceRuntime) -> Result<(), IpcError> {
    if device.of_another() {
        return Err(IpcError::InvalidRequest("device_of_another".into()));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use base64::Engine as _;

    use super::*;
    use crate::keychain::MemorySecretStore;
    use crate::runtime::holder::tests::link_of;

    /// A machine linked to "a", with one browser profile.
    fn machine(label: &str) -> (DeviceRuntime, ProfileStore) {
        let store = || Box::new(MemorySecretStore::default());
        let device = DeviceRuntime::new(store(), store());
        let root = std::env::temp_dir().join(format!("cowork-ch-{label}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        device.profile_host().set_root(root, &device.bridge());
        device.signed_in("a");
        device.key().unwrap();
        device.adopt(link_of(Some("a"))).unwrap();
        let profiles = device.profile_host().store().unwrap();
        profiles.ensure(&"a".repeat(64)).unwrap();
        (device, profiles)
    }

    fn links(device: &DeviceRuntime, person: &str) {
        device.signed_in(person);
        let linking = Linking::begin(device, person.into()).unwrap();
        linking.settle(device).unwrap();
        device.adopt(link_of(Some(person))).unwrap();
    }

    #[test]
    fn an_ordinary_link_replaces_nothing_and_a_change_proves_the_old_key() {
        use ed25519_dalek::Verifier as _;
        let (device, _) = machine("proof");
        let linking = Linking::begin(&device, "a".into()).unwrap();
        let body = linking.body(&device, "tok").unwrap();
        assert!(body.get("replaces").is_none(), "an older server refuses it");

        device.signed_in("b");
        let old_public = device.key().unwrap().public_b64();
        let linking = Linking::begin(&device, "b".into()).unwrap();
        let body = linking.body(&device, "tok").unwrap();
        let new_public = body["pubkey_ed25519"].as_str().unwrap();
        assert_ne!(new_public, old_public);
        assert_eq!(body["replaces"]["pubkey_ed25519"], old_public);
        // The bytes the core checks (`enrolment.replace_proof_payload`).
        let signature: [u8; 64] = device::B64
            .decode(body["replaces"]["proof"].as_str().unwrap())
            .unwrap()
            .try_into()
            .unwrap();
        device::parse_verifying_key(&old_public)
            .unwrap()
            .verify(
                format!("replace\ntok\nb\n{new_public}").as_bytes(),
                &ed25519_dalek::Signature::from_bytes(&signature),
            )
            .expect("signed with the old key");
        linking.settle(&device).unwrap();
        assert_eq!(device.key().unwrap().public_b64(), new_public);
    }

    #[test]
    fn the_next_person_never_gets_the_browser_profiles_of_the_one_before() {
        let (device, profiles) = machine("held");
        device.signed_in("b");
        Linking::begin(&device, "b".into()).unwrap();
        assert_eq!(profiles.keys().len(), 1, "the core may still refuse");
        links(&device, "b");
        assert!(profiles.keys().is_empty());

        // The same when the link had ended by itself: unlinked by "a", or revoked.
        let (device, profiles) = machine("ended");
        device.forget().unwrap();
        links(&device, "a");
        assert_eq!(profiles.keys().len(), 1, "the same person keeps them");
        device.revoke();
        links(&device, "b");
        assert!(profiles.keys().is_empty());
    }

    #[test]
    fn an_open_window_of_the_person_before_is_said_before_anything_changes() {
        let (device, profiles) = machine("open");
        device.signed_in("b");
        let (tx, _rx) = tokio::sync::mpsc::channel(1);
        let slot = ProfileSlot::Isolated("a".repeat(64));
        device.bridge().attach_in(slot, tx);
        let err = Linking::begin(&device, "b".into()).err().unwrap();
        assert_eq!(err.to_string(), "invalid_request:profile_in_use");
        assert_eq!(profiles.keys().len(), 1);
        assert!(refuse_anothers(&device).is_err());
        device.signed_in("a");
        assert!(refuse_anothers(&device).is_ok());
    }
}
