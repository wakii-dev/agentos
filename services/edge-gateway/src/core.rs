//! The core API client — this service's **only** data access.
//!
//! The gateway holds no database connection. `services/runtime/devices` owns the
//! `edge_devices` / `edge_jobs` tables, so everything this process needs to know
//! about a machine or its work arrives over these calls (ADR-0067: one owner per
//! concept, a contract across the language boundary). A second writer in a
//! second language is how two different meanings of "revoked" come to exist.
//!
//! | Call | Answers |
//! |---|---|
//! | [`CoreClient::device`] | who is this machine, is it active, what is its key and pack |
//! | [`CoreClient::presence`] | heartbeat — "should I close this socket?" and the pack version in force |
//! | [`CoreClient::lease`] | the next job for this machine (and the `seq` it travels under), or nothing |
//! | [`CoreClient::resume`] | the jobs still leased to this machine, under their original `seq` |
//! | [`CoreClient::ack`] | the machine acknowledged server→machine frame `seq` |
//! | [`CoreClient::next_seq`] | a `seq` for a frame that is not a job (`policy_pack`, `approval_result`) |
//! | [`CoreClient::report`] | what the machine said about a job it holds |
//! | [`CoreClient::request_approval`] / [`CoreClient::approval_result`] | machine approvals — see [`approvals`] |
//!
//! **The server→machine `seq` is per MACHINE and owned by the core**
//! (`edge_devices.seq_out`, contract `EdgeFrameSeq`). The gateway never numbers a
//! frame itself: a per-connection counter restarts at 0 on every reconnect, and
//! the host then drops every new job as a duplicate of one it already saw (D-6).
//!
//! Every request carries the internal bearer token, has a timeout, and is
//! counted and timed (rules §6.6-§6.7: no external call without a deadline and a
//! metric). A job body is deserialised into the **generated** [`EdgeJob`] type,
//! which is `deny_unknown_fields`: a core that started sending a field the
//! contract does not declare is caught here, at the boundary, instead of being
//! forwarded to a machine that would reject the whole frame.

use std::sync::Arc;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use thiserror::Error;
use tracing::warn;

use crate::config::ChannelConfig;
use crate::contracts::{EdgeJob, PolicyPack};
use crate::metrics::Metrics;

mod approvals;
pub use approvals::{
    ApprovalAnswer, ApprovalDecision, REASON_CORE_UNAVAILABLE, SequencedApproval, SignedApprovalRef,
};

/// Deadline for one internal call. Generous enough for a loaded API pod, short
/// enough that a wedged core API does not pin a connection task indefinitely.
pub const REQUEST_TIMEOUT: Duration = Duration::from_secs(10);

/// `status` value the core returns for a machine it does not know.
pub const STATUS_UNKNOWN: &str = "unknown";
/// The only status that may hold a channel or be handed work.
pub const STATUS_ACTIVE: &str = "active";

#[derive(Debug, Error)]
pub enum CoreError {
    #[error("could not build the core API client: {0}")]
    Build(#[source] reqwest::Error),
    #[error("core API call `{op}` failed: {source}")]
    Transport {
        op: &'static str,
        #[source]
        source: reqwest::Error,
    },
    #[error("core API call `{op}` returned HTTP {status}")]
    Status { op: &'static str, status: u16 },
    #[error("core API call `{op}` returned a body this build cannot parse: {detail}")]
    Shape { op: &'static str, detail: String },
}

/// What the gateway is told about a linked machine.
///
/// Every field but the id is optional because an unknown machine answers
/// `{device_id, status: "unknown"}` — the gateway only ever needs "usable or
/// not", and a probe should not be able to tell the two apart by error shape.
#[derive(Debug, Clone, Deserialize)]
pub struct DeviceRecord {
    pub device_id: String,
    #[serde(default)]
    pub tenant_id: Option<String>,
    #[serde(default)]
    pub user_sub: Option<String>,
    #[serde(default)]
    pub pubkey_ed25519: Option<String>,
    /// SHA-256 of the enrolled device key.
    #[serde(default)]
    pub pubkey_fp: Option<String>,
    /// `kid` (`jti`) of the device credential currently in force. A credential
    /// naming anything else has been superseded by a re-enrolment or revoked —
    /// which is what makes either take effect immediately rather than at the
    /// credential's own expiry. It is also the value an `EdgeFrameRevoke` names
    /// so the machine knows which sealed secrets to wipe (ADR-0066 §5).
    #[serde(default)]
    pub credential_kid: Option<String>,
    pub status: String,
    #[serde(default)]
    pub capabilities: Option<serde_json::Value>,
    /// The signed pack this machine must enforce, as published by the core.
    ///
    /// Deserialised into the **generated** [`PolicyPack`] type, which is
    /// `deny_unknown_fields`: a pack the published schema does not describe is
    /// caught here rather than forwarded to a host that would reject it — and
    /// `None` then means "deny everything", the fail-closed reading.
    #[serde(default)]
    pub policy_pack: Option<PolicyPack>,
    /// Highest server→machine `seq` the core has issued for this machine.
    #[serde(default)]
    pub seq_out: Option<u64>,
    /// Highest machine→server `seq` the core has accepted from this machine.
    #[serde(default)]
    pub seq_in: Option<u64>,
}

impl DeviceRecord {
    /// May this machine hold a channel? Active **and** complete: a row missing
    /// its owner or its key cannot be authenticated, so it is not usable even if
    /// somebody marked it active.
    pub fn is_usable(&self) -> bool {
        self.status == STATUS_ACTIVE && self.user_sub.is_some() && self.pubkey_ed25519.is_some()
    }
}

/// What the machine reported about one job, on its way to the core.
///
/// Mirrors the `ReportBody` the core declares. Built from an inbound `job`
/// frame, so the gateway never invents a status of its own.
#[derive(Debug, Clone, Serialize)]
pub struct JobReport {
    pub device_id: String,
    pub status: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub seq: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result_ref: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub degrade_reason: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub policy_version: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub decision_hash: Option<String>,
}

/// The answer to a heartbeat.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
pub struct Presence {
    /// `false` ⇒ the machine is no longer active and the socket must close.
    #[serde(default)]
    pub active: bool,
    /// Version of the pack currently in force for this machine; `None` when it
    /// has none. A change from what this socket last pushed means "push the new
    /// pack" (A3/B-1/B-5).
    #[serde(default)]
    pub policy_version: Option<u64>,
}

/// A job together with the server→machine `seq` the core assigned to it.
#[derive(Debug, Clone)]
pub struct SequencedJob {
    pub seq: u64,
    pub job: EdgeJob,
}

/// What `resume` hands back: the jobs to re-send and where the host resumes.
#[derive(Debug, Clone)]
pub struct Resumption {
    pub jobs: Vec<SequencedJob>,
    /// Highest machine→server `seq` the core holds; goes into `hello.resume_from`.
    pub resume_from: u64,
}

/// What the core decided about one report.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
pub struct ReportOutcome {
    #[serde(default)]
    pub accepted: bool,
    /// The core already had a report with this `seq` or higher (M5).
    #[serde(default)]
    pub duplicate: bool,
}

#[derive(Debug, Deserialize)]
struct LeaseReply {
    /// Left as raw JSON so a malformed job can be reported precisely rather
    /// than collapsing the whole reply into "could not parse".
    #[serde(default)]
    job: Option<serde_json::Value>,
    #[serde(default)]
    seq: Option<u64>,
}

#[derive(Debug, Deserialize)]
struct ResumeEntry {
    job: serde_json::Value,
    seq: u64,
}

#[derive(Debug, Deserialize)]
struct ResumeReply {
    #[serde(default)]
    jobs: Vec<ResumeEntry>,
    #[serde(default)]
    resume_from: u64,
}

/// `seq` is `null` when the core will not number a frame for this machine —
/// it is no longer active (`services/api/_devices_internal.py::issue_seq`).
/// That is an answer, not a malformed reply (TD-0603).
#[derive(Debug, Deserialize)]
struct SeqReply {
    seq: Option<u64>,
}

#[derive(Debug, Serialize)]
struct LeaseRequest<'a> {
    lease_id: &'a str,
    lease_pod: &'a str,
}

#[derive(Debug, Serialize)]
struct ResumeRequest<'a> {
    lease_id: &'a str,
    lease_pod: &'a str,
    last_seq_in: Option<u64>,
    last_seq_out: Option<u64>,
}

#[derive(Debug, Serialize)]
struct AckRequest {
    seq: u64,
}

/// Cheap to clone: the inner `reqwest::Client` is a connection pool.
#[derive(Debug, Clone)]
pub struct CoreClient {
    http: reqwest::Client,
    base: String,
    token: String,
    pod: String,
    metrics: Arc<Metrics>,
}

impl CoreClient {
    pub fn new(config: &ChannelConfig, metrics: Arc<Metrics>) -> Result<Self, CoreError> {
        let http = reqwest::Client::builder()
            .timeout(REQUEST_TIMEOUT)
            .build()
            .map_err(CoreError::Build)?;
        Ok(Self {
            http,
            base: config.core_api_url.clone(),
            token: config.internal_token.clone(),
            pod: config.pod_name.clone(),
            metrics,
        })
    }

    /// This replica's name, as recorded on a lease.
    pub fn pod(&self) -> &str {
        &self.pod
    }

    pub async fn device(&self, device_id: &str) -> Result<DeviceRecord, CoreError> {
        let op = "device";
        let url = format!("{}/internal/edge/devices/{device_id}", self.base);
        let body: serde_json::Value = self.send(op, self.http.get(url)).await?;
        serde_json::from_value(body).map_err(|error| CoreError::Shape {
            op,
            detail: error.to_string(),
        })
    }

    /// Refresh presence. `active == false` means "this machine is no longer
    /// active" — the caller must close the socket. That is the revocation path
    /// (ADR-0066 §5): the answer to a heartbeat, rather than a separate
    /// notification that could be missed.
    pub async fn presence(&self, device_id: &str) -> Result<Presence, CoreError> {
        let op = "presence";
        let url = format!("{}/internal/edge/devices/{device_id}/presence", self.base);
        self.send(op, self.http.post(url)).await
    }

    /// Lease the next job for this machine, if there is one, with the `seq` the
    /// core assigned to it.
    ///
    /// A job the contract cannot describe is **not** forwarded: it is an error
    /// here, with the parse detail, so the mismatch is fixed rather than
    /// delivered to a host that will reject it anyway. Likewise a job with no
    /// `seq`: numbering it locally is exactly the bug (D-6) this replaces.
    pub async fn lease(
        &self,
        device_id: &str,
        lease_id: &str,
    ) -> Result<Option<SequencedJob>, CoreError> {
        let op = "lease";
        let url = format!("{}/internal/edge/devices/{device_id}/lease", self.base);
        let request = self.http.post(url).json(&LeaseRequest {
            lease_id,
            lease_pod: &self.pod,
        });
        let reply: LeaseReply = self.send(op, request).await?;
        match reply.job {
            None | Some(serde_json::Value::Null) => Ok(None),
            Some(raw) => {
                let seq = reply.seq.ok_or_else(|| CoreError::Shape {
                    op,
                    detail: "a leased job arrived without a `seq`".to_owned(),
                })?;
                Ok(Some(SequencedJob {
                    seq,
                    job: parse_job(op, raw)?,
                }))
            }
        }
    }

    /// Re-attach: move this machine's still-unacknowledged leased jobs onto the
    /// new lease, and learn where the host resumes. Jobs come back in
    /// `dispatch_seq` order, each under the `seq` it was first sent with.
    pub async fn resume(
        &self,
        device_id: &str,
        lease_id: &str,
        last_seq_in: Option<u64>,
        last_seq_out: Option<u64>,
    ) -> Result<Resumption, CoreError> {
        let op = "resume";
        let url = format!("{}/internal/edge/devices/{device_id}/resume", self.base);
        let request = self.http.post(url).json(&ResumeRequest {
            lease_id,
            lease_pod: &self.pod,
            last_seq_in,
            last_seq_out,
        });
        let reply: ResumeReply = self.send(op, request).await?;
        let jobs = reply
            .jobs
            .into_iter()
            .map(|entry| {
                Ok(SequencedJob {
                    seq: entry.seq,
                    job: parse_job(op, entry.job)?,
                })
            })
            .collect::<Result<Vec<_>, CoreError>>()?;
        Ok(Resumption {
            jobs,
            resume_from: reply.resume_from,
        })
    }

    /// The machine acknowledged server→machine frame `seq`. Idempotent on the
    /// core side; the reply body carries nothing the gateway needs.
    pub async fn ack(&self, device_id: &str, seq: u64) -> Result<(), CoreError> {
        let op = "ack";
        let url = format!("{}/internal/edge/devices/{device_id}/ack", self.base);
        self.send_discarding_body(op, self.http.post(url).json(&AckRequest { seq }))
            .await
    }

    /// One server→machine `seq` for a frame that is not a job.
    ///
    /// `Ok(None)` ⇒ the core refused to number one (the machine is not active):
    /// the caller sends nothing, since an un-numbered frame is what D-6 was.
    pub async fn next_seq(&self, device_id: &str) -> Result<Option<u64>, CoreError> {
        let op = "seq";
        let url = format!("{}/internal/edge/devices/{device_id}/seq", self.base);
        let reply: SeqReply = self.send(op, self.http.post(url)).await?;
        Ok(reply.seq)
    }

    /// Forward what the machine said. `accepted == false` means the core refused
    /// it — a stale lease, an already-terminal job, or (with `duplicate`) a frame
    /// it has already seen — which is information, not a failure to retry.
    pub async fn report(
        &self,
        job_id: &str,
        report: &JobReport,
    ) -> Result<ReportOutcome, CoreError> {
        let op = "report";
        let url = format!("{}/internal/edge/jobs/{job_id}/report", self.base);
        let reply: ReportOutcome = self.send(op, self.http.post(url).json(report)).await?;
        if !reply.accepted && !reply.duplicate {
            warn!(job_id, status = %report.status, "core API refused a job report");
        }
        Ok(reply)
    }

    /// [`Self::send`] for a call whose success is the status alone.
    async fn send_discarding_body(
        &self,
        op: &'static str,
        request: reqwest::RequestBuilder,
    ) -> Result<(), CoreError> {
        let started = Instant::now();
        let outcome = match request.bearer_auth(&self.token).send().await {
            Err(source) => Err(CoreError::Transport { op, source }),
            Ok(response) if !response.status().is_success() => Err(CoreError::Status {
                op,
                status: response.status().as_u16(),
            }),
            Ok(_) => Ok(()),
        };
        self.metrics.observe_core_call(
            op,
            match &outcome {
                Ok(()) => "ok",
                Err(CoreError::Status { .. }) => "status",
                Err(_) => "error",
            },
            started.elapsed(),
        );
        outcome
    }

    /// One request: bearer token, timing, counting, status check, decode.
    async fn send<T: serde::de::DeserializeOwned>(
        &self,
        op: &'static str,
        request: reqwest::RequestBuilder,
    ) -> Result<T, CoreError> {
        let started = Instant::now();
        let outcome = self.execute(op, request).await;
        self.metrics.observe_core_call(
            op,
            match &outcome {
                Ok(_) => "ok",
                Err(CoreError::Status { .. }) => "status",
                Err(CoreError::Shape { .. }) => "shape",
                Err(_) => "error",
            },
            started.elapsed(),
        );
        outcome
    }

    async fn execute<T: serde::de::DeserializeOwned>(
        &self,
        op: &'static str,
        request: reqwest::RequestBuilder,
    ) -> Result<T, CoreError> {
        let response = request
            .bearer_auth(&self.token)
            .send()
            .await
            .map_err(|source| CoreError::Transport { op, source })?;
        let status = response.status();
        if !status.is_success() {
            return Err(CoreError::Status {
                op,
                status: status.as_u16(),
            });
        }
        response
            .json::<T>()
            .await
            .map_err(|source| CoreError::Transport { op, source })
    }
}

fn parse_job(op: &'static str, raw: serde_json::Value) -> Result<EdgeJob, CoreError> {
    serde_json::from_value::<EdgeJob>(raw).map_err(|error| CoreError::Shape {
        op,
        detail: error.to_string(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn record(status: &str, with_key: bool) -> DeviceRecord {
        DeviceRecord {
            device_id: "dev_0123456789abcdef".to_owned(),
            tenant_id: Some("fptshop".to_owned()),
            user_sub: Some("finance.lead".to_owned()),
            pubkey_ed25519: with_key.then(|| "A".repeat(43)),
            pubkey_fp: Some("f".repeat(64)),
            credential_kid: Some("dck_0123456789abcdef".to_owned()),
            status: status.to_owned(),
            capabilities: None,
            policy_pack: None,
            seq_out: None,
            seq_in: None,
        }
    }

    #[test]
    fn only_an_active_and_complete_machine_is_usable() {
        assert!(record(STATUS_ACTIVE, true).is_usable());
        assert!(!record("revoked", true).is_usable());
        assert!(!record("pending", true).is_usable());
        assert!(!record(STATUS_UNKNOWN, false).is_usable());
    }

    /// A row marked active but missing its key cannot be authenticated, so it
    /// must not be treated as usable just because the status says so.
    #[test]
    fn an_active_row_without_a_key_is_not_usable() {
        assert!(!record(STATUS_ACTIVE, false).is_usable());
    }

    #[test]
    fn an_unknown_machine_deserialises_from_the_minimal_reply() {
        let parsed: DeviceRecord =
            serde_json::from_str(r#"{"device_id":"dev_ffffffffffffffff","status":"unknown"}"#)
                .expect("the minimal reply must parse");
        assert!(!parsed.is_usable());
        assert_eq!(parsed.status, STATUS_UNKNOWN);
    }

    /// TD-0603: the core answers `{"seq": null}` for a machine that is not
    /// active. RED if `SeqReply.seq` goes back to a bare `u64` — the reply
    /// would fail to parse and be treated as a transport error.
    #[test]
    fn a_null_seq_is_a_refusal_not_a_malformed_reply() {
        let refused: SeqReply = serde_json::from_str(r#"{"seq":null,"error":"inactive"}"#)
            .expect("a null seq must parse");
        assert_eq!(refused.seq, None);
        let issued: SeqReply = serde_json::from_str(r#"{"seq":42}"#).expect("must parse");
        assert_eq!(issued.seq, Some(42));
    }

    #[test]
    fn a_report_omits_the_fields_the_machine_did_not_set() {
        let report = JobReport {
            device_id: "dev_0123456789abcdef".to_owned(),
            status: "running".to_owned(),
            seq: Some(3),
            result_ref: None,
            error: None,
            degrade_reason: None,
            policy_version: None,
            decision_hash: None,
        };
        let json = serde_json::to_string(&report).expect("must serialise");
        assert!(json.contains("\"seq\":3"), "{json}");
        assert!(!json.contains("result_ref"), "{json}");
        assert!(!json.contains("degrade_reason"), "{json}");
    }
}
