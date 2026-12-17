//! The machine's link, and whose it is (#3346: one machine, one person).
//!
//! The channel needs only the machine's own credential, so it would go on taking the work
//! of the person who linked it after somebody else signed in here. The link therefore
//! knows whether the LAST person to sign in is its owner; while that is somebody else,
//! nothing is dialled and nothing runs ([`crate::supervisor`]). A sign-out changes nothing:
//! the machine does not go back to the owner's work because the other person left.
//!
//! It is kept with the link, so a restart does not dial before the session is back. A
//! record of an older build does not say: the channel then waits for the session.

use tokio::sync::watch;

use super::*;

/// Whose the linked machine is.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hold {
    /// Not known yet (an older build's record): the session decides.
    Unknown,
    /// The last person to sign in is the owner.
    Own,
    /// Somebody else signed in: the machine takes no work.
    Another,
}

impl Hold {
    fn known(held: bool) -> Self {
        if held { Self::Another } else { Self::Own }
    }

    fn of(link: &DeviceLink, person: Option<&str>) -> Self {
        Self::known(matches!((&link.owner, person), (Some(owner), Some(person)) if owner != person))
    }
}

/// The last person to sign in, and what follows for the link.
pub struct Holder {
    person: Mutex<Option<String>>,
    hold: watch::Sender<Hold>,
    /// The keychain refused the last change: written again at the next renewal.
    unsaved: AtomicBool,
}

impl Default for Holder {
    fn default() -> Self {
        Self {
            person: Mutex::new(None),
            hold: watch::Sender::new(Hold::Own),
            unsaved: AtomicBool::new(false),
        }
    }
}

impl Holder {
    fn set(&self, hold: Hold) {
        self.hold.send_replace(hold);
    }
}

/// The link record as stored. `gateway_url` and the policy key are re-validated
/// on load: a keychain entry is not a trust anchor for a URL this host dials.
#[derive(Debug, Clone, Serialize, Deserialize)]
struct StoredLink {
    device_id: String,
    status: String,
    approved_caps: Vec<String>,
    credential: String,
    credential_kid: String,
    expires_at: String,
    gateway_url: String,
    server_signing_pubkey: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    owner: Option<String>,
    /// Somebody else was the last to sign in here. Absent in a record of an older build.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    held: Option<bool>,
}

/// The person a machine credential was issued to: the link's owner where an older build
/// did not write it down. Read, not verified — it is this machine's own credential, and
/// the answer can only stop work.
fn credential_owner(credential: &str) -> Option<String> {
    let claims = device::B64.decode(credential.split('.').nth(1)?).ok()?;
    let claims: serde_json::Value = serde_json::from_slice(&claims).ok()?;
    claims.get("sub")?.as_str().map(str::to_string)
}

impl DeviceRuntime {
    /// The machine is linked to somebody other than the person who signed in.
    pub fn of_another(&self) -> bool {
        *self.holder.hold.borrow() == Hold::Another
    }

    pub fn watch_hold(&self) -> watch::Receiver<Hold> {
        self.holder.hold.subscribe()
    }

    /// `person` signed in (or the session was renewed).
    pub fn signed_in(&self, person: &str) {
        let mut last = self.holder.person.lock().expect("holder poisoned");
        *last = Some(person.to_string());
        let Some(link) = self.link() else { return };
        let hold = Hold::of(&link, Some(person));
        let known = *self.holder.hold.borrow() == hold;
        if known && !self.holder.unsaved.load(Ordering::Acquire) {
            return;
        }
        // In memory first: a keychain that refuses must not keep the work going.
        self.holder.set(hold);
        let saved = self.store_link(&link, hold);
        self.holder.unsaved.store(saved.is_err(), Ordering::Release);
        if let Err(err) = saved {
            edge::observe("holder_not_stored", err.code());
        }
    }

    /// The link's record does not say who holds the machine, and nobody signed in yet.
    pub fn waits_for_session(&self) -> bool {
        *self.holder.hold.borrow() == Hold::Unknown
    }

    /// There is no session to wait for: an older record is taken as its owner's.
    pub fn nobody_signed_in(&self) {
        if *self.holder.hold.borrow() == Hold::Unknown {
            self.holder.set(Hold::Own);
        }
    }

    /// Puts the key of a machine that changes hands in place of the old one, whose link,
    /// rules and key are dropped. [`Self::adopt`] comes right after.
    pub fn change_hands(&self, key: &DeviceKey) -> Result<(), DeviceError> {
        self.forget()?;
        key.save(self.keys.as_ref())
    }

    /// Stops what runs in the browsers and what waits for an answer. The jobs themselves
    /// were aborted by the channel, which the extension does not see.
    pub async fn halt(&self, running: Vec<(String, crate::profiles::ProfileSlot)>) {
        self.no_jobs();
        self.approvals.clear();
        let cancels = running.into_iter().map(|(job_id, slot)| async move {
            let mut body = serde_json::Map::new();
            body.insert("job_id".into(), serde_json::json!(job_id));
            let asked = self.bridge.request_in(&slot, "replay.cancel", body);
            match tokio::time::timeout(crate::write_confirm_run::CANCEL_TIMEOUT, asked).await {
                Ok(Ok(_)) => {}
                Ok(Err(err)) => edge::observe("halt_cancel_failed", err.code()),
                Err(_) => edge::observe("halt_cancel_failed", "timeout"),
            }
        });
        futures_util::future::join_all(cancels).await;
    }

    /// Stores a fresh enrolment. Who it belongs to is judged here, not by the caller: the
    /// person may have changed while the server was answering.
    pub fn adopt(&self, link: DeviceLink) -> Result<(), DeviceError> {
        let person = self.holder.person.lock().expect("holder poisoned");
        let hold = Hold::of(&link, person.as_deref());
        self.store_link(&link, hold)?;
        self.holder.set(hold);
        *self.link.lock().expect("link poisoned") = Some(link);
        *self.revoked.lock().expect("revoked poisoned") = None;
        Ok(())
    }

    /// Writes the link record, with what is known about who holds the machine.
    fn store_link(&self, link: &DeviceLink, hold: Hold) -> Result<(), DeviceError> {
        let stored = StoredLink {
            device_id: link.device_id.clone(),
            status: link.status.clone(),
            approved_caps: link.approved_caps.clone(),
            credential: link.credential.expose().to_string(),
            credential_kid: link.credential_kid.clone(),
            expires_at: link.expires_at.clone(),
            gateway_url: link.gateway_url.to_string(),
            server_signing_pubkey: device::B64.encode(link.server_signing_key.to_bytes()),
            owner: link.owner.clone(),
            held: match hold {
                Hold::Unknown => None,
                known => Some(known == Hold::Another),
            },
        };
        let json = serde_json::to_string(&stored)
            .map_err(|e| DeviceError::Response(format!("store:{e}")))?;
        self.links.save(&Secret::new(json))?;
        Ok(())
    }

    /// Brings back the link of a previous run. `Ok(false)` = never linked.
    pub fn restore(&self, core_host: &str) -> Result<bool, DeviceError> {
        let Some(secret) = self.links.load()? else {
            return Ok(false);
        };
        let stored: StoredLink = serde_json::from_str(secret.expose())
            .map_err(|e| DeviceError::Response(format!("stored_link:{e}")))?;
        let owner = stored
            .owner
            .or_else(|| credential_owner(&stored.credential));
        let link = DeviceLink {
            device_id: stored.device_id,
            status: stored.status,
            approved_caps: stored.approved_caps,
            credential: Secret::new(stored.credential),
            credential_kid: stored.credential_kid,
            expires_at: stored.expires_at,
            // Re-validated, not trusted: the record is only as good as the
            // keychain, and this URL is where a signing key answers a challenge.
            gateway_url: device::validate_gateway_url(&stored.gateway_url, core_host)?,
            server_signing_key: device::parse_verifying_key(&stored.server_signing_pubkey)?,
            owner,
        };
        let person = self.holder.person.lock().expect("holder poisoned");
        // Before the link itself: nothing may dial a link that is somebody else's.
        self.holder.set(match (person.as_deref(), stored.held) {
            (None, Some(held)) => Hold::known(held),
            (None, None) => Hold::Unknown,
            (person, _) => Hold::of(&link, person),
        });
        *self.link.lock().expect("link poisoned") = Some(link);
        Ok(true)
    }

    /// Forgets this machine's link **and** its key, so re-linking enrols a new
    /// device rather than resurrecting a revoked one.
    pub fn forget(&self) -> Result<(), DeviceError> {
        // The browser profiles outlive the link: whose sign-ins they hold must too.
        if let (Some(owner), Some(profiles)) =
            (self.link().and_then(|l| l.owner), self.profile_host.store())
        {
            profiles.belongs_to(&owner);
        }
        *self.link.lock().expect("link poisoned") = None;
        self.holder.set(Hold::Own);
        *self.revoked.lock().expect("revoked poisoned") = None;
        self.policy.lock().expect("policy poisoned").forget();
        *self.seq.lock().expect("seq poisoned") = SeqTracker::default();
        self.online.store(false, Ordering::Release);
        // Both stores are cleared even if the first refuses: a key left behind
        // because the link record could not be removed is the one thing that
        // would let a revoked registration come back.
        let links = self.links.clear();
        let keys = self.keys.clear();
        links?;
        keys?;
        Ok(())
    }
}

#[cfg(test)]
#[path = "runtime_holder_tests.rs"]
pub(crate) mod tests;
