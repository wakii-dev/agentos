//! `/edge/connect` — one machine's channel, from handshake to teardown.
//!
//! The machine dials **out**; this service never dials in (AD-08). What happens
//! on the socket, in order:
//!
//! ```text
//!   device                                gateway
//!     │  GET /edge/connect  (Bearer <device_credential>, device_id)
//!     │ ───────────────────────────────────────────────►  verify the credential
//!     │                                                   read the device row
//!     │                                                   cred.sub == row.user_sub ?
//!     │                                                   cred.jti == row.credential_kid ?
//!     │  ◄─────────────── challenge (nonce, lease_hint) ──
//!     │  ── auth (Ed25519 over nonce||lease_hint) ──────►  verify_strict
//!     │     (auth also carries last_seq_in / last_seq_out) ►  core.resume
//!     │  ◄── hello (lease_id, SIGNED policy_pack, resume_from) ─  ACCEPTED
//!     │  ◄─────────── job × N (still-leased, ORIGINAL seq) ──  re-delivery
//!     │  ◄─────────────── job (queued work, core seq) ──────  outbox tick
//!     │  ── ack{seq} ──────────────────────────────────►  core.ack
//!     │  ── job (running / succeeded / degraded) ───────►  forwarded to the core
//!     │  ◄─────────────── ack{seq of that report} ────────  core answered
//!     │  ── heartbeat ─────────────────────────────────►
//!     │  ◄─────────────── policy_pack (core seq) ─────────  presence: new version
//!     │  ── approval_request ──────────────────────────►  core.request_approval
//!     │  ◄──── approval_result (+ signed approval_ref) ────  decided now, or
//!     │  ◄──── approval_result (core seq) ──────────────────  later, outbox tick
//!     │  ◄─────────────── revoke, then close ─────────────  presence said inactive
//! ```
//!
//! Every server→machine frame that carries a `seq` gets it from the core
//! (`edge_devices.seq_out`), never from this process: the sequence is per
//! **machine**, so it must survive a reconnect and a different pod (D-6).
//!
//! How a job gets here: **the gateway pulls** (`core.lease`) on the
//! `outbox_poll` timer, once per attached machine, and only the pod holding that
//! machine's socket ever leases its work. That is the per-device outbox of
//! ADR-0066 §4 — deliberately not a Redis stream with a consumer group
//! (alternative A8), because competing consumers cannot route a job to the pod
//! that happens to hold the connection. The pull also means the gateway needs no
//! inbound notification path and no database connection at all.
//!
//! Four properties are worth stating because they are easy to lose later:
//!
//! * **BYOT at the socket.** A valid credential is not enough: its `sub` must
//!   equal `edge_devices.user_sub`. Combined with the outbox query, which scopes
//!   work to the connected machine's own owner, one person's work has no path to
//!   another person's laptop.
//! * **Authentication completes before the connection is useful.** No job is
//!   leased until the signature verifies — the socket exists, but it is not yet
//!   a channel.
//! * **The machine is told what it may do, in writing.** `hello` carries the
//!   **signed** policy pack the core published; the host verifies the signature
//!   against the key pinned at enrolment and fails closed if it is absent or
//!   bad. The gateway never invents a pack: `null` means "deny everything",
//!   which is the safe reading of "I could not read the policy".
//! * **Revocation lands within 5 s** because presence is polled on a timer
//!   whose ceiling the configuration enforces, and a `false` reply sends
//!   `revoke` and closes. There is no pub/sub to miss, and a revoked machine
//!   cannot keep itself alive by heartbeating (the core only refreshes rows that
//!   are still active).
//!
//! Every frame in and out is the generated contract type, so a frame that the
//! published schema does not describe cannot be sent or accepted.
//!
//! Layout (TD-0604): this file holds the shared types and the pre-upgrade
//! authorisation; [`handshake`] proves the key and resumes, [`outbound`] is the
//! steady-state pump (outbox, presence, policy pushes), [`inbound`] answers what
//! the machine sends, and [`frames`] builds every frame from the contract types.

mod frames;
mod handshake;
mod inbound;
mod outbound;

use std::sync::Arc;
use std::time::Duration;

use axum::extract::ws::WebSocket;
use thiserror::Error;
use tracing::{debug, warn};

use crate::auth::{AuthError, CredentialVerifier};
use crate::config::ChannelConfig;
use crate::core::{CoreClient, CoreError, DeviceRecord, STATUS_UNKNOWN};
use crate::metrics::Metrics;

/// Protocol version carried on every frame.
pub const PROTOCOL_VERSION: i64 = 1;

/// How long the machine has to answer the challenge. Long enough for a slow
/// keychain unlock, short enough that an unauthenticated socket cannot be parked
/// open as a cheap way to consume server resources.
pub const AUTH_TIMEOUT: Duration = Duration::from_secs(20);

/// Silence after which the machine is assumed gone. Matches the core's presence
/// window, so the two sides agree on what "offline" means.
pub const HEARTBEAT_TIMEOUT: Duration = Duration::from_secs(60);

/// Largest inbound (or outbound) WebSocket **message** this channel accepts.
///
/// The transport default is **64 MiB** per message and **16 MiB** per frame
/// (`tungstenite::protocol::WebSocketConfig`), buffered in memory before a
/// single byte is parsed. Every frame here is a small JSON control message —
/// the biggest are a `job` report (the job body plus an `error` the core caps at
/// 2 KiB) and an outbound `hello` carrying the signed policy pack — so the
/// default is five orders of magnitude of headroom per attached machine, and
/// this service is built to hold many thousands of them. One authenticated
/// laptop could ask the pod to hold 64 MiB; a few hundred could end it.
///
/// 1 MiB is far more than any frame in `edge-frame.schema.json` can legitimately
/// need and small enough that the worst case is bounded by the connection count
/// the pod was sized for. A machine that exceeds it has the socket closed, which
/// is the fail-loud direction: a truncated frame silently dropped would look
/// like a job that never reported.
pub const MAX_MESSAGE_BYTES: usize = 1024 * 1024;

/// Largest single WebSocket frame. Half the message ceiling, so a fragmented
/// message is still bounded at every step rather than only in total.
pub const MAX_FRAME_BYTES: usize = 512 * 1024;

/// Ceiling on the outbound buffer. The transport default is **unlimited**, so a
/// machine that stops reading (a wedged host, a dead network that has not timed
/// out yet) makes the pod accumulate frames until it is killed. Must stay above
/// the default 128 KiB write-buffer target plus one whole message, or a legal
/// frame could not be flushed.
pub const MAX_WRITE_BUFFER_BYTES: usize = 2 * 1024 * 1024;

// The relationships between the three ceilings are checked at COMPILE time, not
// by a test: they are properties of the constants themselves, so a build that
// violates one must not exist at all. The transport defaults they must stay
// under are 64 MiB per message and 16 MiB per frame.
const _: () = assert!(MAX_MESSAGE_BYTES < 64 << 20);
const _: () = assert!(MAX_FRAME_BYTES < 16 << 20);
const _: () = assert!(MAX_FRAME_BYTES <= MAX_MESSAGE_BYTES);
const _: () = assert!(MAX_WRITE_BUFFER_BYTES > (128 * 1024) + MAX_MESSAGE_BYTES);

/// Close codes. The device side keys its retry behaviour on these, so they are
/// part of the contract and are documented in the handoff.
pub mod close_code {
    /// The device signature did not verify.
    pub const BAD_SIGNATURE: u16 = 4001;
    /// The machine is not active — revoked, pending, or unknown.
    pub const NOT_ACTIVE: u16 = 4003;
    /// The token was missing, expired or not for this machine's owner.
    pub const UNAUTHORIZED: u16 = 4401;
    /// A timeout: the handshake did not complete in time, or an attached
    /// machine went silent for longer than [`super::HEARTBEAT_TIMEOUT`]. The
    /// close REASON (`auth_timeout` / `heartbeat_timeout`) says which; the device
    /// side treats both as "reconnect" (only 4001/4003 are terminal).
    pub const AUTH_TIMEOUT_CODE: u16 = 4408;
    /// The server is going away (drain, or an internal fault).
    pub const GOING_AWAY: u16 = 1001;
}

/// `outcome` label values for `agentos_edge_connections_total`. A bounded set:
/// never a message, never anything a caller chooses.
pub mod outcome {
    pub const ACCEPTED: &str = "accepted";
    pub const UNAUTHORIZED: &str = "unauthorized";
    pub const NOT_ACTIVE: &str = "not_active";
    pub const NOT_OWNER: &str = "not_owner";
    pub const BAD_SIGNATURE: &str = "bad_signature";
    pub const AUTH_TIMEOUT: &str = "auth_timeout";
    /// An attached machine sent nothing (no frame, no WebSocket ping) for longer
    /// than the heartbeat window. NOT `auth_timeout`: that one means the
    /// handshake never finished, and reporting a dead attached socket under it
    /// sent triage after the credential path (#1567).
    pub const HEARTBEAT_TIMEOUT: &str = "heartbeat_timeout";
    pub const CORE_UNAVAILABLE: &str = "core_unavailable";
    pub const PROTOCOL: &str = "protocol";
}

/// Values of the `X-Edge-Refusal` header on a pre-upgrade **403** (A5). The host
/// keys "forget this link" on them, so they are contract, not prose. A missing
/// or invalid token stays a plain 401 with no header: that is "get a new
/// token", not "this machine is gone".
pub mod refusal {
    pub const HEADER: &str = "x-edge-refusal";
    /// Revoked, expired, pending, or incomplete — not usable, whatever the cause.
    pub const REVOKED: &str = "revoked";
    pub const NOT_OWNER: &str = "not_owner";
    /// The core does not know this machine.
    pub const UNKNOWN: &str = "unknown";
}

#[derive(Debug, Error)]
pub enum ChannelError {
    #[error("{0}")]
    Auth(#[from] AuthError),
    #[error("this machine belongs to someone else")]
    NotOwner,
    #[error("this machine is not active")]
    NotActive,
    #[error("the core does not know this machine")]
    UnknownDevice,
    #[error("the core API is unavailable: {0}")]
    Core(#[from] CoreError),
    #[error("the handshake did not complete in time")]
    Timeout,
    #[error("the machine sent nothing for longer than the heartbeat window")]
    Silent,
    #[error("protocol error: {0}")]
    Protocol(String),
}

impl ChannelError {
    /// The close code and metric label for this refusal. One mapping, so a log
    /// line, a metric and the code the machine sees can never disagree.
    pub fn close(&self) -> (u16, &'static str) {
        match self {
            Self::Auth(AuthError::SignatureMismatch)
            | Self::Auth(AuthError::SignatureMalformed)
            | Self::Auth(AuthError::DeviceKeyMalformed) => {
                (close_code::BAD_SIGNATURE, outcome::BAD_SIGNATURE)
            }
            Self::Auth(_) => (close_code::UNAUTHORIZED, outcome::UNAUTHORIZED),
            Self::NotOwner => (close_code::UNAUTHORIZED, outcome::NOT_OWNER),
            Self::NotActive | Self::UnknownDevice => (close_code::NOT_ACTIVE, outcome::NOT_ACTIVE),
            Self::Core(_) => (close_code::GOING_AWAY, outcome::CORE_UNAVAILABLE),
            Self::Timeout => (close_code::AUTH_TIMEOUT_CODE, outcome::AUTH_TIMEOUT),
            Self::Silent => (close_code::AUTH_TIMEOUT_CODE, outcome::HEARTBEAT_TIMEOUT),
            Self::Protocol(_) => (close_code::GOING_AWAY, outcome::PROTOCOL),
        }
    }

    /// The `X-Edge-Refusal` value for a pre-upgrade refusal that is about the
    /// MACHINE rather than the token, or `None` (⇒ plain 401).
    ///
    /// Only reachable once the credential has verified **and** names this very
    /// device, so the caller already proved it holds this machine's credential;
    /// telling it "revoked" discloses nothing it is not entitled to.
    pub fn refusal(&self) -> Option<&'static str> {
        match self {
            Self::NotActive => Some(refusal::REVOKED),
            Self::NotOwner => Some(refusal::NOT_OWNER),
            Self::UnknownDevice => Some(refusal::UNKNOWN),
            _ => None,
        }
    }
}

/// What the machine's `auth` frame carries.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct AuthProof {
    pub sig: String,
    /// Highest server→machine `seq` the host has processed.
    pub last_seq_in: Option<u64>,
    /// Highest machine→server `seq` the host has sent.
    pub last_seq_out: Option<u64>,
}

/// Everything a connection needs, shared by every connection.
pub struct Channel {
    core: CoreClient,
    verifier: CredentialVerifier,
    metrics: Arc<Metrics>,
    config: ChannelConfig,
}

impl std::fmt::Debug for Channel {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Channel").finish_non_exhaustive()
    }
}

impl Channel {
    pub fn new(config: &ChannelConfig, metrics: Arc<Metrics>) -> Result<Self, ChannelError> {
        Ok(Self {
            core: CoreClient::new(config, Arc::clone(&metrics))?,
            verifier: CredentialVerifier::new(
                &config.signing_pubkey,
                &config.credential_issuer,
                &config.credential_audience,
            )?,
            metrics,
            config: config.clone(),
        })
    }

    /// Check the credential and the device row. Returns the row once the machine
    /// is proven to be this person's, and the credential the one in force.
    ///
    /// Runs **before** the WebSocket upgrade is accepted, so an unauthorised
    /// caller gets an HTTP status rather than a socket.
    pub async fn authorize(
        &self,
        device_id: &str,
        credential: &str,
    ) -> Result<DeviceRecord, ChannelError> {
        let claims = self.verifier.verify(credential)?;
        // The credential names the machine it was minted for. Checking it
        // against the id on the query string closes the gap where a valid
        // credential could be presented for a *different* device row.
        if claims.device_id != device_id {
            warn!(
                device_id,
                "a credential for another machine was presented on this channel"
            );
            return Err(ChannelError::Auth(AuthError::CredentialDeviceMismatch));
        }
        let device = self.core.device(device_id).await?;
        if device.status == STATUS_UNKNOWN {
            return Err(ChannelError::UnknownDevice);
        }
        if !device.is_usable() {
            return Err(ChannelError::NotActive);
        }
        // BYOT at the socket: the person the credential was minted for must be
        // the machine's owner.
        if device.user_sub.as_deref() != Some(claims.sub.as_str()) {
            warn!(
                device_id,
                "a credential holder tried to attach another person's machine"
            );
            return Err(ChannelError::NotOwner);
        }
        // Re-enrolment and revocation take effect HERE, not at the credential's
        // expiry: the core's row names the credential currently in force, and
        // anything else is superseded.
        if device.credential_kid.as_deref() != Some(claims.jti.as_str()) {
            warn!(device_id, "a superseded credential was presented");
            return Err(ChannelError::Auth(AuthError::CredentialSuperseded));
        }
        Ok(device)
    }

    /// Drive one authenticated-but-unproven socket to completion.
    pub async fn serve(self: Arc<Self>, socket: WebSocket, device: DeviceRecord) {
        let device_id = device.device_id.clone();
        match self.run(socket, device).await {
            Ok(()) => debug!(device_id, "channel closed cleanly"),
            Err(error) => {
                let (_, label) = error.close();
                self.metrics.record_connection(label);
                warn!(device_id, %error, "channel ended");
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The close code the machine sees, the metric label and the log line all
    /// come from one mapping — so they cannot drift apart.
    #[test]
    fn each_refusal_maps_to_one_close_code_and_one_label() {
        let cases = [
            (
                ChannelError::Auth(AuthError::SignatureMismatch),
                close_code::BAD_SIGNATURE,
                outcome::BAD_SIGNATURE,
            ),
            (
                ChannelError::Auth(AuthError::TokenMissing),
                close_code::UNAUTHORIZED,
                outcome::UNAUTHORIZED,
            ),
            (
                ChannelError::NotOwner,
                close_code::UNAUTHORIZED,
                outcome::NOT_OWNER,
            ),
            (
                ChannelError::NotActive,
                close_code::NOT_ACTIVE,
                outcome::NOT_ACTIVE,
            ),
            (
                ChannelError::Timeout,
                close_code::AUTH_TIMEOUT_CODE,
                outcome::AUTH_TIMEOUT,
            ),
            (
                ChannelError::Silent,
                close_code::AUTH_TIMEOUT_CODE,
                outcome::HEARTBEAT_TIMEOUT,
            ),
        ];
        for (error, code, label) in cases {
            assert_eq!(error.close(), (code, label), "{error}");
        }
    }
}
