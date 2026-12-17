//! #3346: the machine works only for the person it is linked to.

use std::sync::Arc;

use super::*;
use crate::keychain::{KeychainError, MemorySecretStore};
use crate::policy::fixtures::signing_key;

struct Shared(Arc<MemorySecretStore>);

impl SecretStore for Shared {
    fn save(&self, v: &Secret) -> Result<(), KeychainError> {
        self.0.save(v)
    }
    fn load(&self) -> Result<Option<Secret>, KeychainError> {
        self.0.load()
    }
    fn clear(&self) -> Result<(), KeychainError> {
        self.0.clear()
    }
}

/// The same machine after a restart, every time it is called.
fn machine(links: &Arc<MemorySecretStore>) -> DeviceRuntime {
    DeviceRuntime::new(
        Box::new(MemorySecretStore::default()),
        Box::new(Shared(links.clone())),
    )
}

pub(crate) fn link_of(owner: Option<&str>) -> DeviceLink {
    let claims = device::B64.encode(r#"{"sub":"a"}"#);
    DeviceLink {
        device_id: "dev_7c4ab9e1".into(),
        status: "active".into(),
        approved_caps: vec![],
        credential: Secret::new(format!("h.{claims}.s")),
        credential_kid: "kid-1".into(),
        expires_at: "2026-12-31T00:00:00Z".into(),
        gateway_url: url::Url::parse("wss://agentos.test:8443/edge/connect").unwrap(),
        server_signing_key: signing_key().verifying_key(),
        owner: owner.map(str::to_string),
    }
}

fn hold(device: &DeviceRuntime) -> Hold {
    *device.watch_hold().borrow()
}

#[test]
fn another_person_stops_the_machine_until_its_owner_is_back() {
    let links = Arc::new(MemorySecretStore::default());
    let device = machine(&links);
    device.signed_in("a");
    device.adopt(link_of(Some("a"))).unwrap();
    assert!(!device.status().of_another);
    assert!(device.active_id().is_some());

    device.signed_in("b");
    assert!(device.status().of_another);
    assert!(device.status().linked, "linked — to somebody else");
    assert_eq!(device.active_id(), None, "no chat turn names it");

    // A restart does not dial before the session is back, and a sign-out of "b" does not
    // hand the machine back to the work of "a".
    let again = machine(&links);
    again.restore("agentos.test").unwrap();
    assert_eq!(hold(&again), Hold::Another);
    again.nobody_signed_in();
    assert_eq!(hold(&again), Hold::Another);

    again.signed_in("a");
    assert_eq!(hold(&again), Hold::Own);
    let third = machine(&links);
    third.restore("agentos.test").unwrap();
    assert_eq!(hold(&third), Hold::Own);
}

#[test]
fn a_record_of_an_older_build_waits_for_the_session_and_knows_its_owner() {
    let links = Arc::new(MemorySecretStore::default());
    let device = machine(&links);
    device.store_link(&link_of(None), Hold::Unknown).unwrap();
    assert!(!links.load().unwrap().unwrap().expose().contains("held"));

    let device = machine(&links);
    device.restore("agentos.test").unwrap();
    assert_eq!(hold(&device), Hold::Unknown);
    assert!(!device.status().of_another, "nobody is blamed yet");
    device.signed_in("b"); // the owner is read from the credential: "a"
    assert_eq!(hold(&device), Hold::Another);

    let device = machine(&links);
    device.store_link(&link_of(None), Hold::Unknown).unwrap();
    device.restore("agentos.test").unwrap();
    device.nobody_signed_in();
    assert_eq!(hold(&device), Hold::Own);
}

#[test]
fn the_person_may_change_while_the_machine_is_being_linked() {
    let device = machine(&Arc::new(MemorySecretStore::default()));
    device.signed_in("b");
    device.adopt(link_of(Some("a"))).unwrap();
    assert!(device.of_another());
    // Signed in before the stored link was read: judged when it is.
    let links = Arc::new(MemorySecretStore::default());
    machine(&links).adopt(link_of(Some("a"))).unwrap();
    let device = machine(&links);
    device.signed_in("b");
    device.restore("agentos.test").unwrap();
    assert!(device.of_another());
}

#[test]
fn a_machine_that_changes_hands_has_a_new_key_and_nothing_of_the_old_link() {
    let device = machine(&Arc::new(MemorySecretStore::default()));
    device.signed_in("a");
    device.adopt(link_of(Some("a"))).unwrap();
    let old = device.key().unwrap().public_b64();
    device.signed_in("b");
    let next = DeviceKey::mint();
    device.change_hands(&next).unwrap();
    assert!(device.link().is_none() && !device.of_another());
    assert_eq!(device.key().unwrap().public_b64(), next.public_b64());
    assert_ne!(next.public_b64(), old);
    device.adopt(link_of(Some("b"))).unwrap();
    assert!(device.active_id().is_some());
}

#[tokio::test]
async fn halting_leaves_no_question_of_the_old_work_behind() {
    use crate::contracts::EdgeJobKind;
    let device = machine(&Arc::new(MemorySecretStore::default()));
    let answer = device.approvals().ask(crate::write_gate::PendingAsk {
        job_id: "ej_1".into(),
        kind: EdgeJobKind::ReplayWeb,
        level: 2,
        summary: "Gửi".into(),
        origin: None,
        decision_hash: "h".into(),
        expires_at: chrono::Utc::now(),
        notice: "n".into(),
    });
    device.enter_job();
    device.halt(vec![]).await;
    assert!(answer.await.is_err(), "nobody answers a job that is gone");
    assert_eq!(device.status().jobs_in_flight, 0);
    let wait = std::time::Duration::from_millis(50);
    let next = tokio::time::timeout(wait, device.approvals().next_ask()).await;
    assert!(next.is_err(), "the question went out");
}
