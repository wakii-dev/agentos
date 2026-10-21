//! The machine's run-time state, and the loop that keeps it attached.
//!
//! One place owns "is this machine linked, what rules does it hold, is it
//! online, how many jobs is it running" — so the status card, the enforcer and
//! the channel cannot disagree about it.
//!
//! The link record (device id, credential, gateway, policy key) is kept in the
//! **keychain**, not a file: it carries `device_credential`, which is a
//! credential. It is read once per launch and cached, because on macOS every
//! keychain read by an untrusted binary is a password prompt.
//!
//! [`supervise`] is the only loop: connect → handshake → serve → reconnect with
//! [`crate::edge::backoff_delay`]. A device the gateway *rejected* (bad
//! signature, not active) stops retrying — see [`crate::edge::EdgeError::is_terminal`].

use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

use base64::Engine as _;
use serde::{Deserialize, Serialize};

use crate::contracts::{EdgeFrame, EdgeJob, EdgeJobKind, EdgeJobStatus};
use crate::device::{self, DeviceError, DeviceKey, DeviceLink};
use crate::edge::{self, EdgeError, SeqTracker};
use crate::enforcer::{self, Decision, JobRequest};
use crate::http::CoreClient;
use crate::jobs::{self, ExtensionOutcome, Outcome, form_result};
use crate::keychain::{Secret, SecretStore};
use crate::policy::PolicyState;

/// Keychain account holding the link record.
pub const DEVICE_LINK_ACCOUNT: &str = "device-link";

/// `last_error` (and status) of a machine the gateway revoked.
pub const REVOKED: &str = "device_revoked";

/// What the webview may know about the machine. No credential, no key.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct DeviceStatus {
    /// `true` once the device is enrolled.
    pub linked: bool,
    /// Device id, for the "this machine" row in the portal's device list.
    pub device_id: Option<String>,
    /// Server-side state: `pending` / `active` / `revoked` / `expired`.
    pub status: Option<String>,
    /// Version of the signed policy pack currently applied, if any.
    pub policy_version: Option<u64>,
    /// `true` while the WSS channel is attached.
    pub online: bool,
    /// `true` when the browser extension is connected through the bridge.
    pub extension: bool,
    /// Jobs this machine is running right now.
    pub jobs_in_flight: u64,
    /// Whether this build can run local effects at all. Mobile is a UI-only
    /// mode (ADR-0059 §1), so the UI hides "run on this machine" when false.
    pub local_runtime: bool,
    /// Last channel failure, as a stable code — never a payload.
    pub last_error: Option<String>,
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
}

/// Everything the machine knows about itself.
pub struct DeviceRuntime {
    keys: Box<dyn SecretStore>,
    links: Box<dyn SecretStore>,
    link: Mutex<Option<DeviceLink>>,
    policy: Mutex<PolicyState>,
    seq: Mutex<SeqTracker>,
    online: AtomicBool,
    jobs_in_flight: AtomicU64,
    last_error: Mutex<Option<String>>,
    /// Set once the gateway said this machine is revoked (a `revoke` frame, or
    /// a pre-upgrade 403 `X-Edge-Refusal: revoked|not_owner`). Holds the device
    /// id for the status card; the link, key and rules themselves are already
    /// gone. In memory only: after a restart there is no link, so the card says
    /// "chưa liên kết", which is equally true.
    revoked: Mutex<Option<String>>,
    bridge: std::sync::Arc<crate::bridge::ExtensionBridge>,
    /// Steps of the recording in progress, for the window's counter.
    record_progress: std::sync::Arc<crate::recording::RecordProgress>,
}

impl DeviceRuntime {
    pub fn new(keys: Box<dyn SecretStore>, links: Box<dyn SecretStore>) -> Self {
        Self {
            keys,
            links,
            link: Mutex::new(None),
            policy: Mutex::new(PolicyState::new()),
            seq: Mutex::new(SeqTracker::default()),
            online: AtomicBool::new(false),
            jobs_in_flight: AtomicU64::new(0),
            last_error: Mutex::new(None),
            revoked: Mutex::new(None),
            bridge: std::sync::Arc::new(crate::bridge::ExtensionBridge::new()),
            record_progress: std::sync::Arc::default(),
        }
    }

    /// The real OS keychain, two accounts.
    pub fn from_env() -> Self {
        use crate::keychain::{DEVICE_KEY_ACCOUNT, OsKeychain};
        Self::new(
            Box::new(OsKeychain::for_account(DEVICE_KEY_ACCOUNT)),
            Box::new(OsKeychain::for_account(DEVICE_LINK_ACCOUNT)),
        )
    }

    pub fn bridge(&self) -> std::sync::Arc<crate::bridge::ExtensionBridge> {
        self.bridge.clone()
    }

    pub fn record_progress(&self) -> std::sync::Arc<crate::recording::RecordProgress> {
        self.record_progress.clone()
    }

    /// This machine's signing key, minting one on first use.
    pub fn key(&self) -> Result<DeviceKey, DeviceError> {
        DeviceKey::load_or_create(self.keys.as_ref())
    }

    pub fn status(&self) -> DeviceStatus {
        let link = self.link.lock().expect("link poisoned");
        let revoked = self.revoked.lock().expect("revoked poisoned").clone();
        // A revoked machine has no link any more, but the person must be told
        // why it stopped ("Máy này đã bị thu hồi"), not shown a fresh,
        // never-linked machine as if nothing happened.
        let (linked, device_id, status) = match (link.as_ref(), revoked) {
            (Some(l), _) => (true, Some(l.device_id.clone()), Some(l.status.clone())),
            (None, Some(id)) => (true, Some(id), Some("revoked".to_string())),
            (None, None) => (false, None, None),
        };
        DeviceStatus {
            linked,
            device_id,
            status,
            policy_version: self.policy.lock().expect("policy poisoned").version(),
            online: self.online.load(Ordering::Acquire),
            extension: self.bridge.is_connected(),
            jobs_in_flight: self.jobs_in_flight.load(Ordering::Relaxed),
            local_runtime: cfg!(desktop),
            last_error: self.last_error.lock().expect("error poisoned").clone(),
        }
    }

    /// Stores a fresh enrolment.
    pub fn adopt(&self, link: DeviceLink) -> Result<(), DeviceError> {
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
        };
        let json = serde_json::to_string(&stored)
            .map_err(|e| DeviceError::Response(format!("store:{e}")))?;
        self.links.save(&Secret::new(json))?;
        *self.link.lock().expect("link poisoned") = Some(link);
        *self.revoked.lock().expect("revoked poisoned") = None;
        Ok(())
    }

    /// Brings back the link of a previous run. `Ok(false)` = never linked.
    pub fn restore(&self, core_host: &str) -> Result<bool, DeviceError> {
        let Some(secret) = self.links.load()? else {
            return Ok(false);
        };
        let stored: StoredLink = serde_json::from_str(secret.expose())
            .map_err(|e| DeviceError::Response(format!("stored_link:{e}")))?;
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
            owner: stored.owner,
        };
        *self.link.lock().expect("link poisoned") = Some(link);
        Ok(true)
    }

    /// Forgets this machine's link **and** its key, so re-linking enrols a new
    /// device rather than resurrecting a revoked one.
    pub fn forget(&self) -> Result<(), DeviceError> {
        *self.link.lock().expect("link poisoned") = None;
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

    /// A snapshot of the link, for the channel loop.
    pub fn link(&self) -> Option<DeviceLink> {
        self.link.lock().expect("link poisoned").clone()
    }

    pub fn set_online(&self, online: bool) {
        self.online.store(online, Ordering::Release);
    }

    pub fn set_error(&self, error: Option<String>) {
        *self.last_error.lock().expect("error poisoned") = error;
    }

    /// Verifies and installs a policy pack. Returns the version now in force.
    pub fn apply_policy(
        &self,
        raw: &serde_json::Value,
        user_sub: Option<&str>,
    ) -> Result<crate::policy::Applied, crate::policy::PolicyError> {
        let link = self
            .link()
            .ok_or(crate::policy::PolicyError::Scope("unlinked".into()))?;
        // The enrolled owner wins over the live session: the pack can arrive
        // before the session is restored, and it is the owner the server scoped.
        let owner = link.owner.as_deref().or(user_sub);
        self.policy.lock().expect("policy poisoned").apply(
            raw,
            &link.server_signing_key,
            &link.device_id,
            owner,
            chrono::Utc::now(),
        )
    }

    /// Decides one job against the pack in force.
    pub fn decide(&self, request: &JobRequest) -> (Decision, Option<u64>) {
        let policy = self.policy.lock().expect("policy poisoned");
        let now = chrono::Utc::now();
        let pack = policy.current(now);
        let version = pack.map(|p| p.policy_version.get());
        (enforcer::decide(pack, request), version)
    }

    /// Drops the policy pack without touching the link: the gateway's `hello`
    /// said there is no valid policy (`policy_pack: null`), so every job is
    /// denied until a new pack arrives (A4 — fail closed, not "keep the old").
    pub fn forget_policy(&self) {
        self.policy.lock().expect("policy poisoned").forget();
    }

    /// The gateway revoked this machine (A5/M1): forget the link, the key and
    /// the rules — the credential is dead, so nothing may be attempted with it
    /// again — and remember only enough to tell the person why.
    pub fn revoke(&self) {
        let device_id = self
            .link
            .lock()
            .expect("link poisoned")
            .as_ref()
            .map(|l| l.device_id.clone())
            .or_else(|| self.revoked.lock().expect("revoked poisoned").clone());
        if let Err(err) = self.forget() {
            // The in-memory link, rules and online flag are gone regardless;
            // only the keychain refused. Said out loud, not swallowed.
            edge::observe("revoke_forget_failed", err.code());
        }
        *self.revoked.lock().expect("revoked poisoned") = device_id;
        // The channel aborts every running job before calling this, so their
        // `leave_job` never runs; the counter would otherwise stay stuck.
        self.jobs_in_flight.store(0, Ordering::Relaxed);
        self.set_error(Some(REVOKED.to_string()));
    }

    /// Resolves a path against the grants in force, returning the path to
    /// actually open and the grant's per-file ceiling.
    ///
    /// The **resolved** path is what gets read, never the string from the
    /// payload: `resolve_in_grant` follows symlinks and firmlinks, so opening
    /// the raw path could read a different file than the one the enforcer
    /// allowed. The ceiling comes from the same grant, so a 2 GB file in a
    /// folder capped at 10 MB is refused before it is loaded.
    pub fn resolve_read(
        &self,
        path: &std::path::Path,
    ) -> Result<(std::path::PathBuf, Option<u64>), &'static str> {
        let policy = self.policy.lock().expect("policy poisoned");
        let pack = policy
            .current(chrono::Utc::now())
            .ok_or(crate::policy::PolicyError::DEGRADE_REASON)?;
        let (resolved, grant) = enforcer::resolve_in_grant(
            path,
            &pack.grants,
            crate::contracts::PolicyPackGrantMode::Read,
        )?;
        Ok((resolved, grant.max_bytes.map(|b| b.get())))
    }

    /// Resolves a path this host is about to **write**, against the grants.
    ///
    /// Mirrors [`Self::resolve_read`] with `ReadWrite`, so a read-only grant
    /// does not authorise a write: `resolve_in_grant` skips read-only grants for
    /// this mode, and it also refuses a relative path outright (there is no
    /// working directory a job may lean on). Used by the download move (AD-1) —
    /// the same grant the enforcer approved before the job was dispatched.
    pub fn resolve_write(
        &self,
        path: &std::path::Path,
    ) -> Result<std::path::PathBuf, &'static str> {
        let policy = self.policy.lock().expect("policy poisoned");
        let pack = policy
            .current(chrono::Utc::now())
            .ok_or(crate::policy::PolicyError::DEGRADE_REASON)?;
        let (resolved, _grant) = enforcer::resolve_in_grant(
            path,
            &pack.grants,
            crate::contracts::PolicyPackGrantMode::ReadWrite,
        )?;
        Ok(resolved)
    }

    /// Reads a granted file: resolve, open, check the ceiling, then read at
    /// most `cap + 1` bytes.
    ///
    /// The size is taken from the open handle, not a separate `stat` of the
    /// path, and the read itself is bounded (TD-0602): a file that grows past
    /// the grant's ceiling after the check is refused without ever being held
    /// in memory whole.
    pub fn read_granted(&self, path: &std::path::Path) -> Result<Vec<u8>, String> {
        let (resolved, max_bytes) = self.resolve_read(path).map_err(|r| r.to_string())?;
        let file = std::fs::File::open(&resolved).map_err(|_| "file:unreadable".to_string())?;
        let meta = file.metadata().map_err(|_| "file:unreadable".to_string())?;
        if !meta.is_file() {
            return Err("file:not_a_file".to_string());
        }
        if let Some(cap) = max_bytes
            && meta.len() > cap
        {
            return Err(format!("file:over_grant_cap:{}", meta.len()));
        }
        read_capped(file, max_bytes)
    }

    pub fn seq(&self) -> SeqTracker {
        self.seq.lock().expect("seq poisoned").clone()
    }

    /// `true` when an inbound `seq` has not been taken yet. Does not move the
    /// mark: [`classify`] asks this, and the channel calls [`Self::commit_in`]
    /// only after the frame is on disk (TD-0564). Moving it first meant a frame
    /// the journal could not write was later dropped as a "duplicate" when the
    /// gateway re-sent it.
    pub fn would_accept_in(&self, seq: u64) -> bool {
        self.seq.lock().expect("seq poisoned").would_accept(seq)
    }

    /// Moves the inbound mark to `seq` (monotonic; an older `seq` is a no-op).
    /// Call only once the frame is durably taken.
    pub fn commit_in(&self, seq: u64) -> bool {
        self.seq.lock().expect("seq poisoned").accept_in(seq)
    }

    pub fn next_out(&self) -> u64 {
        self.seq.lock().expect("seq poisoned").next_out()
    }

    pub fn resume_from(&self, seq: u64) {
        self.seq.lock().expect("seq poisoned").resume_from(seq);
    }

    fn enter_job(&self) {
        self.jobs_in_flight.fetch_add(1, Ordering::Relaxed);
    }

    fn leave_job(&self) {
        // Saturating rather than a bare `fetch_sub`: the counter is read by the
        // status card and the heartbeat, and an underflow would report
        // 18 quintillion jobs in flight. Written as a compare-exchange loop on
        // purpose: `fetch_update` is deprecated from Rust 1.99 and its
        // replacement `try_update` is 1.95+, while this crate declares MSRV
        // 1.90 (`Cargo.toml` `rust-version`, = tauri 2.12's own floor) — so
        // neither is usable across the supported range, and clippy rejects
        // both (`deprecated` / `incompatible_msrv`).
        let mut seen = self.jobs_in_flight.load(Ordering::Relaxed);
        while seen > 0 {
            match self.jobs_in_flight.compare_exchange_weak(
                seen,
                seen - 1,
                Ordering::Relaxed,
                Ordering::Relaxed,
            ) {
                Ok(_) => break,
                // Another job started or finished in between: re-read and retry
                // instead of clobbering its update.
                Err(observed) => seen = observed,
            }
        }
    }
}

/// What running a job produced, plus what the user should be told.
pub struct JobReport {
    pub job: EdgeJob,
    /// A notification to raise, e.g. "Đăng nhập thuedientu.gdt.gov.vn để chạy tiếp bước …".
    pub notice: Option<String>,
    /// Recorded steps to persist as a skill recording (`record_web`).
    pub recording: Option<serde_json::Value>,
}

/// Runs one dispatched job to a terminal report.
///
/// Order matters and is the whole point: **decide, then act**. Nothing touches
/// the browser, the disk or the network before the enforcer has allowed it.
pub async fn execute(runtime: &DeviceRuntime, core: &CoreClient, job: &EdgeJob) -> JobReport {
    runtime.enter_job();
    let report = execute_inner(runtime, core, job).await;
    runtime.leave_job();
    report
}

async fn execute_inner(runtime: &DeviceRuntime, core: &CoreClient, job: &EdgeJob) -> JobReport {
    let request = jobs::job_request(job);
    let (decision, policy_version) = runtime.decide(&request);
    let hash = policy_version.map(|v| enforcer::decision_hash(&request, v));

    if let Some((status, outcome)) = jobs::refusal(&decision) {
        edge::observe(
            "job_denied",
            outcome.degrade_reason.as_deref().unwrap_or("unknown"),
        );
        return JobReport {
            job: jobs::report(job, status, outcome, policy_version, hash),
            notice: None,
            recording: None,
        };
    }

    if !jobs::is_supported(&job.kind) {
        return JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Degraded,
                Outcome::degraded(jobs::UNSUPPORTED_KIND),
                policy_version,
                hash,
            ),
            notice: None,
            recording: None,
        };
    }

    // An effect the grants do not already authorise needs a person: the
    // enforcer answers `Ask` (`write_effects = "ask"`, or a delete/send under
    // `"grant"`), the approval travels over the channel as an
    // `approval_request`, and until it is answered the job is not run — an
    // unanswered request degrades rather than proceeding. A write into a folder
    // the person granted does not come through here at all: `decide` answers
    // `Allow`, because the grant IS the approval (spec O-2).
    if let Decision::Ask { .. } = decision {
        return JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Degraded,
                Outcome::degraded(enforcer::WRITE_DENIED),
                policy_version,
                hash,
            ),
            notice: None,
            recording: None,
        };
    }

    match job.kind {
        EdgeJobKind::ReplayWeb | EdgeJobKind::RecordWeb => {
            run_browser_job(runtime, core, job, policy_version, hash).await
        }
        EdgeJobKind::FileRead => run_file_read(runtime, core, job, policy_version, hash).await,
        // Unreachable: `is_supported` above refused these.
        _ => JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Degraded,
                Outcome::degraded(jobs::UNSUPPORTED_KIND),
                policy_version,
                hash,
            ),
            notice: None,
            recording: None,
        },
    }
}

/// Hands a browser job to the extension and turns its answer into a report.
async fn run_browser_job(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let recording = job.kind == EdgeJobKind::RecordWeb;
    let kind = if recording {
        "record.start"
    } else {
        "replay.start"
    };
    let body = jobs::browser_request_body(job);

    let answer = match runtime.bridge.request(kind, body).await {
        Ok(frame) => frame,
        Err(err) => {
            let reason = if err.code() == "native_app_not_running" {
                jobs::EXTENSION_MISSING
            } else {
                "extension_unavailable"
            };
            return JobReport {
                job: jobs::report(
                    job,
                    EdgeJobStatus::Degraded,
                    Outcome::degraded(reason),
                    policy_version,
                    hash,
                ),
                notice: Some("Chưa kết nối được tiện ích trình duyệt.".into()),
                recording: None,
            };
        }
    };

    match jobs::read_extension_outcome(&answer.body) {
        ExtensionOutcome::LoginRequired { system } => JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Degraded,
                Outcome::degraded(jobs::LOGIN_REQUIRED),
                policy_version,
                hash,
            ),
            notice: Some(jobs::login_notice(job, system.as_deref())),
            recording: None,
        },
        ExtensionOutcome::Failed { reason } => JobReport {
            job: jobs::report(
                job,
                EdgeJobStatus::Failed,
                Outcome::failed(reason),
                policy_version,
                hash,
            ),
            notice: None,
            recording: None,
        },
        ExtensionOutcome::Recorded { steps, .. } => {
            // `record_web` IS an artifact kind server-side
            // (`activities/edge_dispatch.py::ARTIFACT_KINDS`): the server minted
            // an object key, signed a PUT for it, and `_terminal_outputs` holds
            // the report to `verify_result_ref(expected_key)`. Reporting
            // "succeeded" with no `result_ref` therefore failed the step with
            // "Kết quả từ máy không hợp lệ". So the steps go up as the artifact,
            // and `recording` is kept only for what the window shows.
            let outcome = form_result::upload_json(core, job, "edge.recording", &steps).await;
            let status = if outcome.error.is_some() {
                EdgeJobStatus::Failed
            } else if outcome.degrade_reason.is_some() {
                EdgeJobStatus::Degraded
            } else {
                EdgeJobStatus::Succeeded
            };
            JobReport {
                job: jobs::report(job, status, outcome, policy_version, hash),
                notice: None,
                recording: Some(steps),
            }
        }
        ExtensionOutcome::Done { download, result } => {
            // R-8: a read-back result is held to `payload.result_fields` and
            // uploaded as the artifact (`jobs::form_result::finish`).
            if let Some(outcome) = form_result::finish(core, job, result).await {
                let status = if outcome.error.is_some() {
                    EdgeJobStatus::Failed
                } else {
                    EdgeJobStatus::Succeeded
                };
                return JobReport {
                    job: jobs::report(job, status, outcome, policy_version, hash),
                    notice: None,
                    recording: None,
                };
            }
            // Nothing downloaded ⇒ nothing to upload; the step still succeeded.
            let Some(name) = download else {
                return JobReport {
                    job: jobs::report(
                        job,
                        EdgeJobStatus::Succeeded,
                        Outcome::default(),
                        policy_version,
                        hash,
                    ),
                    notice: None,
                    recording: None,
                };
            };
            let outcome = upload_download(runtime, core, job, &name).await;
            let status = if outcome.error.is_some() {
                EdgeJobStatus::Failed
            } else if outcome.degrade_reason.is_some() {
                EdgeJobStatus::Degraded
            } else {
                EdgeJobStatus::Succeeded
            };
            JobReport {
                job: jobs::report(job, status, outcome, policy_version, hash),
                notice: None,
                recording: None,
            }
        }
    }
}

/// Verifies the file Chrome downloaded, moves it into the granted folder, and
/// PUTs it to the presigned target (AD-1).
///
/// The extension reports an absolute path because it cannot choose one (see
/// `crate::downloads`), so the path is treated as a claim and checked in three
/// steps before a byte is read:
///
/// 1. it must resolve inside the user's own download folder — the check that
///    stops a compromised extension naming `~/.ssh/id_rsa`;
/// 2. the file must measure exactly what was reported;
/// 3. the destination inside the job's `download_dir` must pass the **write**
///    grant, which is the same grant the enforcer approved before the browser
///    was told anything.
///
/// Only then is it moved and read through [`DeviceRuntime::read_granted`], so
/// the grant's per-file ceiling still applies to what gets uploaded.
async fn upload_download(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    report: &jobs::DownloadReport,
) -> Outcome {
    let Some(dir) = job
        .payload
        .get(jobs::payload::DOWNLOAD_DIR)
        .and_then(|v| v.as_str())
    else {
        return Outcome::failed("payload:download_dir_missing");
    };
    let Some(root) = crate::downloads::downloads_root() else {
        return Outcome::failed(crate::downloads::ROOT_UNKNOWN);
    };
    // (1) + (2): inside the download folder, and the size it was reported as.
    let source = match crate::downloads::accept_downloaded(&report.path, report.bytes, &root) {
        Ok(path) => path,
        Err(reason) => return Outcome::degraded(reason),
    };
    // The name comes from the resolved file, not from the reported string, so a
    // directory component can never survive into the destination.
    let Ok(name) = crate::files::safe_file_name(&source) else {
        return Outcome::failed("file:name_rejected");
    };
    let destination = std::path::Path::new(dir).join(name);
    // (3) The move is a write, so it goes through the write grant.
    let destination = match runtime.resolve_write(&destination) {
        Ok(path) => path,
        Err(reason) if reason == crate::enforcer::GRANT_MISS => {
            return Outcome::degraded(crate::enforcer::GRANT_MISS);
        }
        Err(reason) => return Outcome::failed(reason),
    };

    let target = match jobs::upload_target(job) {
        Ok(target) => target,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    if let Err(reason) = crate::downloads::move_into(&source, &destination) {
        return Outcome::failed(reason);
    }
    // Read back through the grants: the ceiling is the grant's promise, and the
    // file now lives where the job said it would.
    let bytes = match runtime.read_granted(&destination) {
        Ok(bytes) => bytes,
        Err(reason) if reason == crate::enforcer::GRANT_MISS => {
            return Outcome::degraded(crate::enforcer::GRANT_MISS);
        }
        Err(reason) => return Outcome::failed(reason),
    };
    let reference = match jobs::result_ref(&target, &bytes) {
        Ok(reference) => reference,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    match core
        .put_bytes("edge.result", &target.url, bytes, &target.content_type)
        .await
    {
        Ok(()) => Outcome::success(reference),
        Err(err) => Outcome::failed(format!("upload:{}", err.code())),
    }
}

/// Reads a granted file and uploads it.
async fn run_file_read(
    runtime: &DeviceRuntime,
    core: &CoreClient,
    job: &EdgeJob,
    policy_version: Option<u64>,
    hash: Option<String>,
) -> JobReport {
    let outcome = match job
        .payload
        .get(jobs::payload::PATH)
        .and_then(|v| v.as_str())
    {
        None => Outcome::failed("payload:path_missing"),
        Some(path) => match jobs::upload_target(job) {
            Err(err) => Outcome::failed(err.degrade_reason().to_string()),
            // Read through the grants, not through the payload string: the
            // resolved path is the one the enforcer allowed.
            Ok(target) => match runtime.read_granted(std::path::Path::new(path)) {
                Err(reason) if reason == crate::enforcer::GRANT_MISS => {
                    Outcome::degraded(crate::enforcer::GRANT_MISS)
                }
                Err(reason) => Outcome::failed(reason),
                Ok(bytes) => match jobs::result_ref(&target, &bytes) {
                    Err(err) => Outcome::failed(err.degrade_reason().to_string()),
                    Ok(reference) => match core
                        .put_bytes("edge.result", &target.url, bytes, &target.content_type)
                        .await
                    {
                        Ok(()) => Outcome::success(reference),
                        Err(err) => Outcome::failed(format!("upload:{}", err.code())),
                    },
                },
            },
        },
    };
    let status = if outcome.error.is_some() {
        EdgeJobStatus::Failed
    } else if outcome.degrade_reason.is_some() {
        EdgeJobStatus::Degraded
    } else {
        EdgeJobStatus::Succeeded
    };
    JobReport {
        job: jobs::report(job, status, outcome, policy_version, hash),
        notice: None,
        recording: None,
    }
}

/// Classifies an inbound frame for the channel loop, so the dispatch table is
/// one testable function rather than a nest inside an async loop.
///
/// `Run` carries the job itself, which is a generated type without `PartialEq`;
/// comparisons in tests therefore match on the variant and read the job's own
/// fields, rather than this enum growing a hand-written equality for a wire
/// shape it does not own.
#[derive(Debug, Clone)]
pub enum ChannelAction {
    /// Run this job and report it.
    Run(Box<EdgeJob>),
    /// Verify and apply this pack, then ack the sequence.
    Policy(u64),
    /// A person decided; `true` when approved.
    Approval { job_id: String, approved: bool },
    /// The credential is dead: wipe and stop.
    Revoked,
    /// The gateway durably took this host's outbound frame `seq` (a report).
    Acked(u64),
    /// Nothing to do (ack, heartbeat, duplicate).
    Ignore(&'static str),
}

impl ChannelAction {
    /// The variant name, for log lines and for comparing in tests without
    /// requiring equality on a generated wire type.
    pub fn label(&self) -> &str {
        match self {
            Self::Run(_) => "run",
            Self::Policy(_) => "policy",
            Self::Approval { .. } => "approval",
            Self::Revoked => "revoked",
            Self::Acked(_) => "acked",
            Self::Ignore(reason) => reason,
        }
    }

    /// `true` when this frame was dropped as already-handled or not-ours.
    pub fn is_ignored(&self) -> bool {
        matches!(self, Self::Ignore(_))
    }
}

/// Reads `reader` to the end, but never more than `cap + 1` bytes.
///
/// One byte over the ceiling is enough to know the source is too large, so
/// that is all that is read; the error names the bytes seen, not the size.
pub(crate) fn read_capped<R: std::io::Read>(
    reader: R,
    cap: Option<u64>,
) -> Result<Vec<u8>, String> {
    use std::io::Read as _;
    let mut bytes = Vec::new();
    let read = match cap {
        Some(cap) => reader.take(cap.saturating_add(1)).read_to_end(&mut bytes),
        None => {
            let mut reader = reader;
            reader.read_to_end(&mut bytes)
        }
    };
    read.map_err(|_| "file:unreadable".to_string())?;
    if let Some(cap) = cap
        && bytes.len() as u64 > cap
    {
        return Err(format!("file:over_grant_cap:{}", bytes.len()));
    }
    Ok(bytes)
}

/// Decides what to do with a frame, applying the duplicate rule.
///
/// Pure with respect to the sequence mark: a sequenced frame is a duplicate when
/// its `seq` is not newer than the last one **durably** taken, and the caller
/// commits the new mark after the journal write ([`DeviceRuntime::commit_in`]).
pub fn classify(runtime: &DeviceRuntime, frame: &EdgeFrame) -> ChannelAction {
    match frame {
        EdgeFrame::Job(job) => {
            if !runtime.would_accept_in(job.seq.0) {
                return ChannelAction::Ignore("duplicate_job");
            }
            ChannelAction::Run(Box::new(job.job.clone()))
        }
        EdgeFrame::PolicyPack(pack) => {
            if !runtime.would_accept_in(pack.seq.0) {
                return ChannelAction::Ignore("duplicate_policy");
            }
            ChannelAction::Policy(pack.seq.0)
        }
        EdgeFrame::ApprovalResult(result) => {
            if !runtime.would_accept_in(result.seq.0) {
                return ChannelAction::Ignore("duplicate_approval");
            }
            ChannelAction::Approval {
                job_id: result.job_id.as_str().to_string(),
                approved: matches!(
                    result.decision,
                    crate::contracts::schemas::EdgeFrameApprovalResultDecision::Approved
                ),
            }
        }
        EdgeFrame::Revoke(_) => ChannelAction::Revoked,
        EdgeFrame::Ack(ack) => ChannelAction::Acked(ack.seq.0),
        EdgeFrame::Heartbeat(_) => ChannelAction::Ignore("heartbeat"),
        // Handshake frames outside the handshake are a protocol error the loop
        // logs; acting on them would be worse than ignoring them.
        EdgeFrame::Challenge(_) | EdgeFrame::Auth(_) | EdgeFrame::Hello(_) => {
            ChannelAction::Ignore("handshake_out_of_band")
        }
        EdgeFrame::ApprovalRequest(_) => ChannelAction::Ignore("own_frame"),
    }
}

/// `true` when the loop should keep retrying after this failure.
pub fn should_retry(err: &EdgeError) -> bool {
    !err.is_terminal()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::keychain::MemorySecretStore;
    use crate::policy::fixtures::{far_future, pack_body, sign, signing_key};

    fn runtime() -> DeviceRuntime {
        DeviceRuntime::new(
            Box::new(MemorySecretStore::default()),
            Box::new(MemorySecretStore::default()),
        )
    }

    fn link(server_key: &ed25519_dalek::SigningKey) -> DeviceLink {
        DeviceLink {
            device_id: "dev_7c4ab9e1".into(),
            status: "active".into(),
            approved_caps: vec!["replay_web".into()],
            credential: Secret::new("cred"),
            credential_kid: "kid-1".into(),
            expires_at: "2026-12-31T00:00:00Z".into(),
            gateway_url: url::Url::parse("wss://agentos.test:8443/edge/connect").unwrap(),
            server_signing_key: server_key.verifying_key(),
            owner: Some("finance.lead".into()),
        }
    }

    fn frame(value: serde_json::Value) -> EdgeFrame {
        edge::parse_frame(&value.to_string()).expect("contract frame")
    }

    fn job_frame(seq: u64, job_id: &str) -> EdgeFrame {
        frame(serde_json::json!({
            "v": 1, "t": "job", "seq": seq,
            "job": {
                "job_id": job_id, "run_id": "run_1", "step_id": "s1",
                "kind": "replay_web", "payload": {}, "status": "queued",
                "timeout_at": "2026-12-31T00:00:00Z",
            }
        }))
    }

    #[test]
    fn an_unlinked_machine_says_so_without_inventing_a_device() {
        let status = runtime().status();
        assert!(!status.linked);
        assert_eq!(status.device_id, None);
        assert_eq!(status.policy_version, None);
        assert!(!status.online);
        assert!(!status.extension);
        assert_eq!(status.jobs_in_flight, 0);
    }

    #[test]
    fn the_status_payload_carries_no_credential() {
        // RED when DeviceStatus grows a credential/key field: the webview must
        // never be able to read either.
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).expect("adopt");
        let json = serde_json::to_string(&runtime.status()).unwrap();
        assert!(!json.contains("cred"), "{json}");
        assert!(!json.contains("kid-1"), "{json}");
        assert!(json.contains("\"device_id\":\"dev_7c4ab9e1\""), "{json}");
    }

    #[test]
    fn a_link_survives_a_restart_and_is_revalidated_on_the_way_back() {
        let keys = std::sync::Arc::new(MemorySecretStore::default());
        let links = std::sync::Arc::new(MemorySecretStore::default());
        struct Shared(std::sync::Arc<MemorySecretStore>);
        impl SecretStore for Shared {
            fn save(&self, v: &Secret) -> Result<(), crate::keychain::KeychainError> {
                self.0.save(v)
            }
            fn load(&self) -> Result<Option<Secret>, crate::keychain::KeychainError> {
                self.0.load()
            }
            fn clear(&self) -> Result<(), crate::keychain::KeychainError> {
                self.0.clear()
            }
        }
        let first = DeviceRuntime::new(
            Box::new(Shared(keys.clone())),
            Box::new(Shared(links.clone())),
        );
        first.adopt(link(&signing_key())).expect("adopt");

        let second = DeviceRuntime::new(Box::new(Shared(keys)), Box::new(Shared(links)));
        assert!(second.restore("agentos.test").expect("restore"));
        assert_eq!(second.status().device_id.as_deref(), Some("dev_7c4ab9e1"));

        // RED when the stored gateway is trusted blindly: a tampered keychain
        // entry could aim this machine's signing key at another host.
        assert_eq!(
            second.restore("other.host").unwrap_err().code(),
            "gateway_url_rejected"
        );
    }

    #[test]
    fn a_user_scoped_pack_applies_before_the_session_is_restored() {
        // The channel attaches with the device credential alone, so the pack can
        // land while there is no session yet: the enrolled owner must decide.
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        let mut body = pack_body(1, far_future());
        body["scope"] =
            serde_json::json!({ "user_sub": "finance.lead", "device_id": "dev_7c4ab9e1" });
        assert_eq!(
            runtime
                .apply_policy(&sign(&body), None)
                .expect("owner from the link")
                .version(),
            1
        );
        body["policy_version"] = serde_json::json!(2);
        body["scope"]["user_sub"] = serde_json::json!("someone.else");
        assert!(
            runtime.apply_policy(&sign(&body), None).is_err(),
            "another owner is refused"
        );
    }

    #[test]
    fn a_machine_that_was_never_linked_restores_cleanly() {
        assert!(!runtime().restore("agentos.test").expect("first run"));
    }

    #[test]
    fn forgetting_drops_the_link_the_key_and_the_rules() {
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        let _ = runtime.key().unwrap();
        runtime
            .apply_policy(&sign(&pack_body(1, far_future())), None)
            .expect("policy applies");
        assert_eq!(runtime.status().policy_version, Some(1));

        runtime.forget().expect("forget");
        let status = runtime.status();
        assert!(!status.linked);
        assert_eq!(status.policy_version, None);
        assert!(!status.online);
        // The key is gone too, so re-linking enrols a NEW device rather than
        // resurrecting one the server may have revoked.
        assert_eq!(
            DeviceKey::load(&MemorySecretStore::default())
                .unwrap_err()
                .code(),
            "device_not_linked"
        );
    }

    #[test]
    fn a_policy_pack_only_applies_to_a_linked_machine() {
        let runtime = runtime();
        let err = runtime
            .apply_policy(&sign(&pack_body(1, far_future())), None)
            .expect_err("an unlinked machine has no pinned key to verify against");
        assert_eq!(err.code(), "policy_invalid");
    }

    #[test]
    fn with_no_pack_in_force_every_job_is_denied() {
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        let (decision, version) = runtime.decide(&JobRequest::new(EdgeJobKind::FileRead, 0));
        assert_eq!(decision.deny_reason(), Some("policy_invalid"));
        assert_eq!(version, None);
    }

    #[test]
    fn a_duplicate_job_frame_is_ignored_rather_than_run_twice() {
        // RED when the seq gate is dropped from classify(): a resumed
        // connection replays frames, so the same job would run again.
        let runtime = runtime();
        assert!(matches!(
            classify(&runtime, &job_frame(1, "ej_11111111")),
            ChannelAction::Run(_)
        ));
        // The channel commits the mark once the job is on disk.
        runtime.commit_in(1);
        assert_eq!(
            classify(&runtime, &job_frame(1, "ej_11111111")).label(),
            "duplicate_job"
        );
        // A newer sequence still runs.
        assert!(matches!(
            classify(&runtime, &job_frame(2, "ej_22222222")),
            ChannelAction::Run(_)
        ));
    }

    #[test]
    fn a_capped_read_stops_one_byte_past_the_ceiling() {
        // TD-0602. RED when the read is unbounded: the source is drained whole
        // (here 1 MiB) before the size is checked.
        struct Counting<R>(R, std::rc::Rc<std::cell::Cell<usize>>);
        impl<R: std::io::Read> std::io::Read for Counting<R> {
            fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                let n = self.0.read(buf)?;
                self.1.set(self.1.get() + n);
                Ok(n)
            }
        }
        let seen = std::rc::Rc::new(std::cell::Cell::new(0));
        let big = std::io::Read::take(std::io::repeat(7), 1 << 20);
        let err = read_capped(Counting(big, seen.clone()), Some(16)).unwrap_err();
        assert_eq!(err, "file:over_grant_cap:17");
        assert_eq!(seen.get(), 17, "read at most cap + 1 bytes");
        assert_eq!(read_capped(&b"abc"[..], Some(3)).unwrap(), b"abc");
        assert_eq!(read_capped(&b"abcd"[..], None).unwrap(), b"abcd");
    }

    #[test]
    fn a_frame_that_was_not_written_down_is_not_a_duplicate_when_resent() {
        // TD-0564. RED when classify() moves the mark itself: the journal write
        // failed, nothing was acked, the gateway re-sends seq 1 — and it must
        // run then, not be dropped as already handled.
        let runtime = runtime();
        for _ in 0..2 {
            assert!(matches!(
                classify(&runtime, &job_frame(1, "ej_11111111")),
                ChannelAction::Run(_)
            ));
        }
        assert_eq!(runtime.seq().last_in, 0, "classify must not move the mark");
        assert!(runtime.commit_in(1));
        assert!(!runtime.commit_in(1), "committing twice is a no-op");
        assert_eq!(runtime.seq().last_in, 1);
    }

    #[test]
    fn each_frame_type_is_classified_once_and_only_once() {
        let runtime = runtime();
        assert_eq!(
            classify(
                &runtime,
                &frame(serde_json::json!({ "v": 1, "t": "ack", "seq": 1 }))
            )
            .label(),
            "acked"
        );
        assert_eq!(
            classify(
                &runtime,
                &frame(serde_json::json!({ "v": 1, "t": "heartbeat" }))
            )
            .label(),
            "heartbeat"
        );
        assert_eq!(
            classify(
                &runtime,
                &frame(serde_json::json!({
                    "v": 1, "t": "revoke", "device_id": "dev_7c4ab9e1", "kid": "kid-1"
                }))
            )
            .label(),
            "revoked"
        );
        let approved = classify(
            &runtime,
            &frame(serde_json::json!({
                "v": 1, "t": "approval_result", "seq": 5,
                "job_id": "ej_9f1c2d3e", "decision": "approved"
            })),
        );
        assert!(
            matches!(&approved, ChannelAction::Approval { job_id, approved: true } if job_id == "ej_9f1c2d3e"),
            "{approved:?}"
        );
        let rejected = classify(
            &runtime,
            &frame(serde_json::json!({
                "v": 1, "t": "approval_result", "seq": 6,
                "job_id": "ej_9f1c2d3e", "decision": "rejected"
            })),
        );
        assert!(
            matches!(
                &rejected,
                ChannelAction::Approval {
                    approved: false,
                    ..
                }
            ),
            "{rejected:?}"
        );
        assert_eq!(
            classify(
                &runtime,
                &frame(serde_json::json!({ "v": 1, "t": "hello", "lease_id": "l1" }))
            )
            .label(),
            "handshake_out_of_band"
        );
    }

    #[test]
    fn revocation_denies_everything_immediately() {
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        runtime
            .apply_policy(&sign(&pack_body(1, far_future())), None)
            .unwrap();
        runtime.set_online(true);
        runtime.revoke();
        assert_eq!(runtime.status().policy_version, None);
        assert!(!runtime.status().online);
        assert_eq!(
            runtime
                .decide(&JobRequest::new(EdgeJobKind::FileRead, 0))
                .0
                .deny_reason(),
            Some("policy_invalid")
        );
    }

    #[test]
    fn a_revoked_machine_forgets_its_credential_and_says_why_it_stopped() {
        // A5/M1. RED when `revoke` goes back to "drop the rules only": the link
        // (and its `device_credential`) stays, `supervise` finds a link and
        // dials again with a dead credential for ever, and the card keeps
        // saying "Đã liên kết".
        let keys = std::sync::Arc::new(MemorySecretStore::default());
        struct Shared(std::sync::Arc<MemorySecretStore>);
        impl SecretStore for Shared {
            fn save(&self, v: &Secret) -> Result<(), crate::keychain::KeychainError> {
                self.0.save(v)
            }
            fn load(&self) -> Result<Option<Secret>, crate::keychain::KeychainError> {
                self.0.load()
            }
            fn clear(&self) -> Result<(), crate::keychain::KeychainError> {
                self.0.clear()
            }
        }
        let runtime = DeviceRuntime::new(
            Box::new(Shared(keys.clone())),
            Box::new(MemorySecretStore::default()),
        );
        runtime.adopt(link(&signing_key())).unwrap();
        let _ = runtime.key().unwrap();
        assert!(keys.load().unwrap().is_some());

        runtime.revoke();

        assert!(
            runtime.link().is_none(),
            "no link ⇒ the loop does not redial"
        );
        assert!(keys.load().unwrap().is_none(), "the device key is gone");
        let status = runtime.status();
        // What the window needs for "Máy này đã bị thu hồi" (`machine.ts`).
        assert!(status.linked);
        assert_eq!(status.status.as_deref(), Some("revoked"));
        assert_eq!(status.device_id.as_deref(), Some("dev_7c4ab9e1"));
        assert_eq!(status.last_error.as_deref(), Some(REVOKED));
        let json = serde_json::to_string(&status).unwrap();
        assert!(!json.contains("cred"), "{json}");

        // "Gỡ liên kết" afterwards really is a clean slate.
        runtime.forget().unwrap();
        assert!(!runtime.status().linked);
    }

    #[test]
    fn a_hello_without_a_pack_withdraws_the_one_in_force() {
        // A4 at the runtime level: `forget_policy` drops the rules, keeps the
        // link — the machine is still enrolled, it just may not act.
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        runtime
            .apply_policy(&sign(&pack_body(1, far_future())), None)
            .unwrap();
        runtime.forget_policy();
        assert_eq!(runtime.status().policy_version, None);
        assert!(runtime.status().linked);
    }

    #[test]
    fn a_rejected_device_stops_retrying() {
        assert!(!should_retry(&EdgeError::Rejected(
            edge::CLOSE_BAD_SIGNATURE
        )));
        assert!(!should_retry(&EdgeError::Rejected(edge::CLOSE_NOT_ACTIVE)));
        assert!(should_retry(&EdgeError::Transport("connect".into())));
    }

    #[tokio::test]
    async fn a_downloading_browser_job_reaches_the_browser_when_the_folder_is_granted() {
        // Replaces the test that pinned the defect (senior review 2026-10-18,
        // F-1 → TD-0499/TD-0543): under the policy pack the server now signs
        // for a machine holding `file.write` — `write_effects = "grant"` —
        // a download into a granted folder is no longer stopped at the write
        // gate. RED when `enforcer::decide_effect` stops allowing a `Write`
        // under `grant`, or when `execute_inner` grows a gate before the
        // browser again: `degrade_reason` goes back to `write_denied` and every
        // downloading job is dead on a real machine (DE O-3).
        //
        // The chain, every link verified: `upload_download` requires
        // `payload.download_dir` → `jobs::job_request` puts it in `writes` →
        // `JobRequest::effect()` is `Write` → `enforcer::decide` grant-checks
        // that path FIRST and only then reads `write_effects`.
        //
        // How far this test reaches: the extension dispatch — the link that was
        // previously unreachable. There is no browser in a unit test, so the
        // job degrades `extension_missing`, which is the proof it got past the
        // gate and asked for a browser. "The file lands on S3" is device E2E 2
        // (headed Chromium), not this test.
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        let granted = std::env::temp_dir().join(format!("cowork-wgate-{}", std::process::id()));
        std::fs::create_dir_all(&granted).expect("granted folder");
        let mut body = pack_body(1, far_future());
        body["grants"] = serde_json::json!([
            { "id": "g1", "root": granted.to_string_lossy(), "mode": "read_write" }
        ]);
        body["allowlist"] = serde_json::json!({ "origins": ["https://portal.test"], "apps": [] });
        // Member for member what `devices/policy_pack.py::build_pack` emits for
        // a machine holding `file.write`, not a narrower fixture.
        body["approval"] = serde_json::json!({
            "write_effects": "grant",
            "allow_vision_fallback": false,
            "overlay_timeout_s": 120,
        });
        runtime
            .apply_policy(&sign(&body), None)
            .expect("a pack the server would really sign");

        let core =
            CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap())
                .unwrap();
        let download_job = |dir: &str| -> EdgeJob {
            serde_json::from_value(serde_json::json!({
                "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_1", "step_id": "download-bang-ke",
                "kind": "replay_web",
                "payload": {
                    "level": 1,
                    "origin": "https://portal.test",
                    "download_dir": dir,
                    "steps": [{ "seq": 0, "action": "navigate", "url": "https://portal.test/" }],
                    "upload": {
                        "url": "https://s3.agentos.test/b/out.csv?X-Amz-Signature=abc",
                        "object_key": "out.csv",
                    },
                },
                "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
            }))
            .unwrap()
        };

        let report = execute(&runtime, &core, &download_job(&granted.to_string_lossy())).await;
        assert_eq!(
            report.job.degrade_reason.as_deref(),
            Some(jobs::EXTENSION_MISSING),
            "a write into a granted folder must pass the gate and reach the browser"
        );
        assert_ne!(
            report.job.degrade_reason.as_deref(),
            Some(enforcer::WRITE_DENIED),
            "the write gate must not stop a folder the person granted"
        );
        assert_eq!(report.job.status, EdgeJobStatus::Degraded);
        assert!(report.job.error.is_none(), "degrade, not fail");
        assert!(
            report.notice.is_some(),
            "the person is told the browser extension is not connected"
        );

        // The other direction, in the same test because they are one rule: a
        // download folder OUTSIDE every grant is still refused, and refused
        // BEFORE the browser is asked anything.
        let outside = std::env::temp_dir().join(format!("cowork-ungranted-{}", std::process::id()));
        std::fs::create_dir_all(&outside).expect("ungranted folder");
        let refused = execute(&runtime, &core, &download_job(&outside.to_string_lossy())).await;
        assert_eq!(
            refused.job.degrade_reason.as_deref(),
            Some(enforcer::GRANT_MISS),
            "`grant` must not widen WHERE a job may write"
        );
        assert!(refused.notice.is_none(), "the extension was never asked");
        assert!(!runtime.bridge().is_connected());
        assert_eq!(
            runtime.status().jobs_in_flight,
            0,
            "the counter must unwind"
        );
        let _ = std::fs::remove_dir_all(&granted);
        let _ = std::fs::remove_dir_all(&outside);
    }

    /// A one-shot presigned-PUT target on the loopback: answers 200 and hands
    /// back the request head and body, or `None` when nothing came.
    async fn fake_object_store() -> (u16, tokio::task::JoinHandle<Option<(String, Vec<u8>)>>) {
        use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        let handle = tokio::spawn(async move {
            let (mut stream, _) =
                tokio::time::timeout(std::time::Duration::from_secs(2), listener.accept())
                    .await
                    .ok()?
                    .ok()?;
            let mut raw = Vec::new();
            let mut chunk = [0u8; 4096];
            let head_end = loop {
                let n = stream.read(&mut chunk).await.ok()?;
                if n == 0 {
                    return None;
                }
                raw.extend_from_slice(&chunk[..n]);
                if let Some(at) = raw.windows(4).position(|w| w == b"\r\n\r\n") {
                    break at + 4;
                }
            };
            let head = String::from_utf8_lossy(&raw[..head_end]).to_ascii_lowercase();
            let length: usize = head
                .lines()
                .find_map(|l| l.strip_prefix("content-length:"))
                .and_then(|v| v.trim().parse().ok())
                .unwrap_or(0);
            while raw.len() < head_end + length {
                let n = stream.read(&mut chunk).await.ok()?;
                if n == 0 {
                    break;
                }
                raw.extend_from_slice(&chunk[..n]);
            }
            let _ = stream
                .write_all(b"HTTP/1.1 200 OK\r\ncontent-length: 0\r\nconnection: close\r\n\r\n")
                .await;
            Some((head, raw[head_end..].to_vec()))
        });
        (port, handle)
    }

    /// A linked machine with a pack that allows `https://portal.test` at level 1.
    fn allowing_runtime() -> DeviceRuntime {
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        let mut body = pack_body(1, far_future());
        body["allowlist"] = serde_json::json!({ "origins": ["https://portal.test"], "apps": [] });
        runtime.apply_policy(&sign(&body), None).expect("pack");
        runtime
    }

    /// Plays the extension: answers the next `replay.start` with `done`.
    fn answer_replay(runtime: &DeviceRuntime, done: serde_json::Value) {
        let bridge = runtime.bridge();
        let (tx, mut rx) = tokio::sync::mpsc::channel::<serde_json::Value>(4);
        bridge.attach(tx);
        tokio::spawn(async move {
            let Some(request) = rx.recv().await else {
                return;
            };
            assert_eq!(request["type"], "replay.start");
            // The presigned target and the field list stay in the host.
            assert!(request.get("upload").is_none());
            assert!(request.get("result_fields").is_none());
            bridge.deliver(crate::native::ExtensionFrame {
                id: request["id"].as_str().unwrap().to_string(),
                kind: "replay.done".into(),
                body: done.as_object().unwrap().clone(),
            });
        });
    }

    fn read_back_job(port: u16, result_fields: serde_json::Value) -> EdgeJob {
        serde_json::from_value(serde_json::json!({
            "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_1", "step_id": "nop-to-khai",
            "kind": "replay_web",
            "payload": {
                "level": 1,
                "origin": "https://portal.test",
                "steps": [
                    { "seq": 0, "action": "click", "selectors": [{ "strategy": "css", "value": "#gui" }] },
                    { "seq": 1, "action": "read_text", "result_field": "so_hoa_don",
                      "selectors": [{ "strategy": "css", "value": "#so" }] },
                ],
                "result_fields": result_fields,
                "upload": {
                    "url": format!("http://127.0.0.1:{port}/b/out.json?X-Amz-Signature=abc"),
                    "object_key": "out.json",
                    "headers": { "Content-Type": "application/json" },
                },
            },
            "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
        }))
        .unwrap()
    }

    #[tokio::test]
    async fn a_read_back_result_is_uploaded_as_json_through_the_presigned_put() {
        // R-8. RED when the result branch goes (the job reports succeeded with
        // no `result_ref` and the server has nothing to read back), or when it
        // grows a second upload path that drops the signed Content-Type.
        let runtime = allowing_runtime();
        let (port, store) = fake_object_store().await;
        answer_replay(
            &runtime,
            serde_json::json!({
                "status": "success", "steps_run": 2, "steps_skipped": 0,
                "result": { "so_hoa_don": "Số hoá đơn: 0001234" },
            }),
        );
        let core =
            CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap())
                .unwrap();
        let report = execute(
            &runtime,
            &core,
            &read_back_job(port, serde_json::json!(["so_hoa_don"])),
        )
        .await;

        assert_eq!(
            report.job.status,
            EdgeJobStatus::Succeeded,
            "{:?}",
            report.job.error
        );
        let (head, body) = store.await.unwrap().expect("the result was PUT");
        assert!(
            head.starts_with("put /b/out.json?x-amz-signature=abc"),
            "{head}"
        );
        assert!(head.contains("content-type: application/json"), "{head}");
        let uploaded: serde_json::Value = serde_json::from_slice(&body).unwrap();
        assert_eq!(
            uploaded,
            serde_json::json!({ "so_hoa_don": "Số hoá đơn: 0001234" })
        );
        let reference = report.job.result_ref.expect("result_ref");
        assert_eq!(reference.bytes, body.len() as u64);
        assert_eq!(*reference.sha256, jobs::sha256_hex(&body));
        assert_eq!(*reference.object_key, "out.json");
        assert!(report.recording.is_none());
    }

    #[tokio::test]
    async fn a_result_with_the_wrong_fields_fails_and_uploads_nothing() {
        // RED when `check_result_fields` is not applied: a replay that skipped
        // a read (or read one nobody asked for) would be uploaded as succeeded.
        let runtime = allowing_runtime();
        let (port, store) = fake_object_store().await;
        answer_replay(
            &runtime,
            serde_json::json!({ "status": "success", "result": { "so_hoa_don": "1" } }),
        );
        let core =
            CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap())
                .unwrap();
        let report = execute(
            &runtime,
            &core,
            &read_back_job(port, serde_json::json!(["so_hoa_don", "trang_thai"])),
        )
        .await;
        assert_eq!(report.job.status, EdgeJobStatus::Failed);
        assert_eq!(
            report.job.error.as_deref(),
            Some(form_result::RESULT_FIELDS_MISMATCH)
        );
        assert!(report.job.result_ref.is_none());
        assert!(store.await.unwrap().is_none(), "nothing may be uploaded");
    }

    #[tokio::test]
    async fn a_job_is_denied_before_anything_is_dispatched() {
        // The ordering invariant: with no pack, the extension is never asked and
        // no file is touched — the report comes straight from the enforcer.
        let runtime = runtime();
        runtime.adopt(link(&signing_key())).unwrap();
        let core =
            CoreClient::new(crate::http::HostConfig::new("https://agentos.test:8443/api").unwrap())
                .unwrap();
        let job: EdgeJob = serde_json::from_value(serde_json::json!({
            "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_1", "step_id": "s1",
            "kind": "replay_web",
            "payload": { "level": 1, "origin": "https://evil.example" },
            "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
        }))
        .unwrap();
        let report = execute(&runtime, &core, &job).await;
        assert_eq!(report.job.status, EdgeJobStatus::Degraded);
        assert_eq!(report.job.degrade_reason.as_deref(), Some("policy_invalid"));
        assert!(report.job.error.is_none());
        assert!(!runtime.bridge().is_connected());
        assert_eq!(
            runtime.status().jobs_in_flight,
            0,
            "the counter must unwind"
        );
    }
}
