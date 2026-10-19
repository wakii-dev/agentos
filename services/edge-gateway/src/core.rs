//! The core API client — this service's **only** data access.
//!
//! The gateway holds no database connection. `services/runtime/devices` owns the
//! `edge_devices` / `edge_jobs` tables, so everything this process needs to know
//! about a machine or its work arrives over four calls (ADR-0067: one owner per
//! concept, a contract across the language boundary). A second writer in a
//! second language is how two different meanings of "revoked" come to exist.
//!
//! | Call | Answers |
//! |---|---|
//! | [`CoreClient::device`] | who is this machine, is it active, what is its key |
//! | [`CoreClient::presence`] | heartbeat — and "should I close this socket?" |
//! | [`CoreClient::lease`] | the next job for this machine, or nothing |
//! | [`CoreClient::report`] | what the machine said about a job it holds |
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

#[derive(Debug, Deserialize)]
struct PresenceReply {
    #[serde(default)]
    active: bool,
}

#[derive(Debug, Deserialize)]
struct LeaseReply {
    /// Left as raw JSON so a malformed job can be reported precisely rather
    /// than collapsing the whole reply into "could not parse".
    #[serde(default)]
    job: Option<serde_json::Value>,
}

#[derive(Debug, Deserialize)]
struct ReportReply {
    #[serde(default)]
    accepted: bool,
}

#[derive(Debug, Serialize)]
struct LeaseRequest<'a> {
    lease_id: &'a str,
    lease_pod: &'a str,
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

    /// Refresh presence. `false` means "this machine is no longer active" — the
    /// caller must close the socket. That is the revocation path (ADR-0066 §5):
    /// the answer to a heartbeat, rather than a separate notification that could
    /// be missed.
    pub async fn presence(&self, device_id: &str) -> Result<bool, CoreError> {
        let op = "presence";
        let url = format!("{}/internal/edge/devices/{device_id}/presence", self.base);
        let reply: PresenceReply = self.send(op, self.http.post(url)).await?;
        Ok(reply.active)
    }

    /// Lease the next job for this machine, if there is one.
    ///
    /// A job the contract cannot describe is **not** forwarded: it is an error
    /// here, with the parse detail, so the mismatch is fixed rather than
    /// delivered to a host that will reject it anyway.
    pub async fn lease(
        &self,
        device_id: &str,
        lease_id: &str,
    ) -> Result<Option<EdgeJob>, CoreError> {
        let op = "lease";
        let url = format!("{}/internal/edge/devices/{device_id}/lease", self.base);
        let request = self.http.post(url).json(&LeaseRequest {
            lease_id,
            lease_pod: &self.pod,
        });
        let reply: LeaseReply = self.send(op, request).await?;
        match reply.job {
            None | Some(serde_json::Value::Null) => Ok(None),
            Some(raw) => serde_json::from_value::<EdgeJob>(raw)
                .map(Some)
                .map_err(|error| CoreError::Shape {
                    op,
                    detail: error.to_string(),
                }),
        }
    }

    /// Forward what the machine said. `false` means the core refused it — a
    /// stale lease or an already-terminal job — which is information, not a
    /// failure to retry.
    pub async fn report(&self, job_id: &str, report: &JobReport) -> Result<bool, CoreError> {
        let op = "report";
        let url = format!("{}/internal/edge/jobs/{job_id}/report", self.base);
        let reply: ReportReply = self.send(op, self.http.post(url).json(report)).await?;
        if !reply.accepted {
            warn!(job_id, status = %report.status, "core API refused a job report");
        }
        Ok(reply.accepted)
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
