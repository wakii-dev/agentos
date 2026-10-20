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
//!     │  ── approval_request ──────────────────────────►
//!     │  ◄─────────────── approval_result (rejected) ─────  fail closed, T-12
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

use std::sync::Arc;
use std::time::{Duration, Instant};

use axum::extract::ws::{CloseFrame, Message, WebSocket};
use chrono::Utc;
use futures_util::{SinkExt, StreamExt};
use thiserror::Error;
use tracing::{debug, info, warn};

use crate::auth::{AuthError, CredentialVerifier, mint_nonce, verify_device_signature};
use crate::config::ChannelConfig;
use crate::contracts::{
    EdgeFrame, EdgeFrameAck, EdgeFrameAckT, EdgeFrameApprovalResult,
    EdgeFrameApprovalResultDecision, EdgeFrameApprovalResultT, EdgeFrameChallenge,
    EdgeFrameChallengeT, EdgeFrameHello, EdgeFrameHelloT, EdgeFrameJob, EdgeFrameJobT,
    EdgeFramePolicyPack, EdgeFramePolicyPackT, EdgeFrameRevoke, EdgeFrameRevokeT, EdgeFrameSeq,
    EdgeFrameVersion, EdgeJob, PolicyPack,
};
use crate::core::{CoreClient, CoreError, DeviceRecord, JobReport, Presence, STATUS_UNKNOWN};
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
    /// The handshake did not complete in time.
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

    async fn run(&self, socket: WebSocket, device: DeviceRecord) -> Result<(), ChannelError> {
        let (mut sink, mut stream) = socket.split();
        let device_id = device.device_id.clone();
        // The lease names this connection's hold on the machine. Random rather
        // than derived from the device id: it must differ per attempt so a
        // signature from an earlier attempt cannot be replayed on this one.
        let lease_id: String = format!("lease_{}", &mint_nonce()?[..16]);
        let nonce = mint_nonce()?;

        // ── Prove possession of the key ──────────────────────────────────────
        send(&mut sink, challenge_frame(&nonce, &lease_id)?).await?;
        let proof = match tokio::time::timeout(AUTH_TIMEOUT, read_auth(&mut stream)).await {
            Ok(result) => result?,
            Err(_) => {
                close(&mut sink, &ChannelError::Timeout).await;
                return Err(ChannelError::Timeout);
            }
        };
        let pubkey = device
            .pubkey_ed25519
            .as_deref()
            .ok_or(ChannelError::NotActive)?;
        if let Err(error) = verify_device_signature(pubkey, &proof.sig, &nonce, Some(&lease_id)) {
            close(&mut sink, &ChannelError::Auth(error)).await;
            return Err(ChannelError::Auth(AuthError::SignatureMismatch));
        }

        // ── Resume ───────────────────────────────────────────────────────────
        // Jobs leased on a socket that died are still the machine's: the core
        // moves them onto this lease and hands them back under the `seq` they
        // were first sent with, so the host either runs them or recognises a
        // duplicate it already holds (A2/A6/D-6). Without this answer `hello`
        // cannot say where to resume, so a core that cannot give it ends the
        // attempt; the host reconnects with backoff.
        let resumption = match self
            .core
            .resume(&device_id, &lease_id, proof.last_seq_in, proof.last_seq_out)
            .await
        {
            Ok(resumption) => resumption,
            Err(error) => {
                let error = ChannelError::Core(error);
                close(&mut sink, &error).await;
                return Err(error);
            }
        };

        // ── Accepted ─────────────────────────────────────────────────────────
        // The pack travels here, in `hello`, rather than being fetched by the
        // machine: it is the first thing the host needs and it is already in
        // hand from the authorisation read, so a separate round trip would only
        // add a window in which the machine is attached but unable to work.
        send(
            &mut sink,
            hello_frame(
                &lease_id,
                device.policy_pack.clone(),
                resumption.resume_from,
            )?,
        )
        .await?;
        for leased in resumption.jobs {
            let job_id = leased.job.job_id.to_string();
            send(&mut sink, job_frame(leased.seq, leased.job)?).await?;
            self.metrics.record_job_event("redelivered");
            info!(
                device_id,
                job_id,
                seq = leased.seq,
                "leased job re-delivered"
            );
        }
        if device.policy_pack.is_none() {
            // Not an error — the machine denies every job, which is the correct
            // fail-closed state — but it is operationally invisible otherwise,
            // and "everything is denied and nobody knows why" is the worst way
            // to find out.
            warn!(
                device_id,
                "attached with NO policy pack: the machine will deny every job"
            );
            self.metrics.record_job_event("policy_missing");
        }
        self.metrics.record_connection(outcome::ACCEPTED);
        self.metrics.attached(self.core.pod(), 1);
        info!(device_id, lease_id, "machine attached");

        let result = self.pump(&mut sink, &mut stream, &device, &lease_id).await;
        self.metrics.attached(self.core.pod(), -1);
        if let Err(error) = &result {
            let (_, label) = error.close();
            debug!(device_id, label, "channel teardown");
        }
        result
    }

    /// The steady state: deliver work, forward reports, keep presence fresh.
    async fn pump(
        &self,
        sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
        stream: &mut (impl StreamExt<Item = Result<Message, axum::Error>> + Unpin),
        device: &DeviceRecord,
        lease_id: &str,
    ) -> Result<(), ChannelError> {
        let mut outbox = tokio::time::interval(self.config.outbox_poll);
        let mut presence = tokio::time::interval(self.config.presence_interval);
        let mut last_heard = Instant::now();
        // The pack version this socket last delivered (in `hello` or a push).
        let mut pushed_policy: Option<u64> = device
            .policy_pack
            .as_ref()
            .map(|pack| pack.policy_version.get());

        loop {
            tokio::select! {
                // A frame from the machine.
                incoming = stream.next() => {
                    let Some(message) = incoming else {
                        return Ok(()); // the machine hung up
                    };
                    last_heard = Instant::now();
                    match message {
                        Ok(Message::Text(text)) => {
                            if let Some(reply) = self.handle_frame(&text, device).await? {
                                send(sink, reply).await?;
                            }
                        }
                        Ok(Message::Close(_)) => return Ok(()),
                        // Ping/Pong are handled by the transport; binary frames
                        // are not part of this protocol (every frame is JSON).
                        Ok(Message::Binary(_)) => {
                            return Err(ChannelError::Protocol(
                                "binary frames are not part of this protocol".to_owned(),
                            ));
                        }
                        Ok(_) => {}
                        Err(error) => {
                            return Err(ChannelError::Protocol(error.to_string()));
                        }
                    }
                }

                // Is there work for this machine?
                _ = outbox.tick() => {
                    // A failed outbox read means "no job this tick", not "this
                    // machine goes away": the core API restarting for a second
                    // would otherwise drop EVERY attached machine at once, and
                    // they would all reconnect together. Counted (and timed) by
                    // `observe_core_call`, so a wedged core is visible as
                    // `agentos_edge_core_requests_total{op="lease",outcome!="ok"}`
                    // rather than as a log line per connection per second.
                    //
                    // The presence branch below deliberately does NOT do this:
                    // revocation travels in its reply, so an unanswered
                    // heartbeat must close the socket (fail-closed).
                    match self.core.lease(&device.device_id, lease_id).await {
                        Ok(Some(leased)) => {
                            let seq = leased.seq;
                            let job_id = leased.job.job_id.to_string();
                            send(sink, job_frame(seq, leased.job)?).await?;
                            self.metrics.record_job_event("delivered");
                            info!(device_id = %device.device_id, job_id, seq,
                                  "job delivered");
                        }
                        Ok(None) => {}
                        Err(error) => {
                            self.metrics.record_job_event("lease_error");
                            debug!(device_id = %device.device_id, %error,
                                   "outbox read failed; keeping the channel");
                        }
                    }
                }

                // Still alive, still allowed?
                _ = presence.tick() => {
                    let reply = self.core.presence(&device.device_id).await?;
                    if !reply.active {
                        // Revoked (or expired) — say so, then go. The machine
                        // wipes its sealed secrets on this frame (ADR-0066 §5),
                        // keyed on the CREDENTIAL's kid: the pubkey fingerprint
                        // identifies the machine's key, not the credential that
                        // was issued against it, and wiping by the wrong name
                        // wipes nothing.
                        let kid = device.credential_kid.clone().unwrap_or_default();
                        if let Ok(frame) = revoke_frame(&device.device_id, &kid) {
                            let _ = send(sink, frame).await;
                        }
                        close(sink, &ChannelError::NotActive).await;
                        info!(device_id = %device.device_id, "channel closed: machine revoked");
                        return Err(ChannelError::NotActive);
                    }
                    if last_heard.elapsed() > HEARTBEAT_TIMEOUT {
                        close(sink, &ChannelError::Timeout).await;
                        return Err(ChannelError::Timeout);
                    }
                    self.refresh_policy(sink, &device.device_id, reply, &mut pushed_policy)
                        .await?;
                }
            }
        }
    }

    /// Push the pack in force when its version differs from the one this socket
    /// last delivered (A3/B-1/B-5) — so a new grant, a withdrawn one or a pack
    /// about to expire reaches the machine without waiting for a reconnect.
    ///
    /// A failed core read here is NOT fatal: presence already answered, so
    /// revocation is unaffected, and the push is retried on the next beat
    /// because `pushed` is left unchanged. Only a failed socket write ends the
    /// channel.
    async fn refresh_policy(
        &self,
        sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
        device_id: &str,
        presence: Presence,
        pushed: &mut Option<u64>,
    ) -> Result<(), ChannelError> {
        if presence.policy_version == *pushed {
            return Ok(());
        }
        let Some(version) = presence.policy_version else {
            // The pack was withdrawn. There is no frame for "no pack" outside
            // `hello`, so nothing is pushed; the host keeps enforcing the last
            // one until it expires or the channel re-attaches (hello null ⇒ the
            // host forgets it). Said once per change, not once per beat.
            warn!(
                device_id,
                "the policy pack was withdrawn; nothing to push until re-attach"
            );
            self.metrics.record_job_event("policy_missing");
            *pushed = None;
            return Ok(());
        };
        let record = match self.core.device(device_id).await {
            Ok(record) => record,
            Err(error) => {
                self.metrics.record_job_event("policy_push_error");
                warn!(device_id, %error, "could not read the new policy pack; retrying next beat");
                return Ok(());
            }
        };
        let Some(pack) = record.policy_pack else {
            warn!(
                device_id,
                version, "presence names a policy version but the core returned no pack"
            );
            self.metrics.record_job_event("policy_missing");
            *pushed = Some(version);
            return Ok(());
        };
        let seq = match self.core.next_seq(device_id).await {
            Ok(seq) => seq,
            Err(error) => {
                self.metrics.record_job_event("policy_push_error");
                warn!(device_id, %error, "could not number the policy push; retrying next beat");
                return Ok(());
            }
        };
        let delivered = pack.policy_version.get();
        send(sink, policy_pack_frame(seq, pack)?).await?;
        *pushed = Some(delivered);
        self.metrics.record_job_event("policy_pushed");
        info!(
            device_id,
            seq,
            policy_version = delivered,
            "policy pack pushed"
        );
        Ok(())
    }

    /// One inbound frame, and the reply it deserves (if any).
    ///
    /// A `job` frame is a report, answered with `ack{seq}` once the core has
    /// ruled on it (M4) — the host keeps the report journalled until then. A
    /// core that fails on a report is logged and counted but does NOT end the
    /// socket (M8): the report stays in the host's journal and is re-sent on the
    /// next attach. An `ack` is forwarded to the core so the job it names is no
    /// longer re-delivered on resume. A `heartbeat` is liveness. An `approval_request` is the local enforcer asking for a
    /// person — answered, **fail closed**, with `approval_result{rejected}`
    /// until the approval-mirroring task (T-12) can raise a real human task:
    /// the machine then degrades that job to a resolvable state, which a person
    /// can see and act on. Staying silent would leave the host waiting on a
    /// reply that never comes, and tearing the socket down would lose the
    /// channel over a frame the contract explicitly allows.
    ///
    /// Anything the server has no business receiving (`challenge`, `hello`,
    /// `revoke`, a policy push) is a protocol error, not something to
    /// half-apply.
    async fn handle_frame(
        &self,
        text: &str,
        device: &DeviceRecord,
    ) -> Result<Option<EdgeFrame>, ChannelError> {
        let frame: EdgeFrame = serde_json::from_str(text)
            .map_err(|error| ChannelError::Protocol(error.to_string()))?;
        match frame {
            EdgeFrame::Job(reported) => {
                let job = reported.job;
                let job_id = job.job_id.to_string();
                let status = job.status.to_string();
                let report = JobReport {
                    device_id: device.device_id.clone(),
                    status: status.clone(),
                    seq: Some(*reported.seq),
                    result_ref: job
                        .result_ref
                        .as_ref()
                        .and_then(|value| serde_json::to_value(value).ok()),
                    error: job.error.clone(),
                    degrade_reason: job.degrade_reason.clone(),
                    policy_version: job.policy_version.map(|value| value.get() as i64),
                    decision_hash: job.decision_hash.as_ref().map(|hash| hash.to_string()),
                };
                match self.core.report(&job_id, &report).await {
                    // Accepted, a duplicate, or refused as stale/terminal: in
                    // every case the core has decided, and re-sending will not
                    // change its answer — so the host may drop its journal.
                    Ok(_) => {
                        self.metrics.record_job_event(&status);
                        Ok(Some(ack_frame(*reported.seq, Some(&job_id))?))
                    }
                    Err(error) => {
                        self.metrics.record_job_event("report_error");
                        warn!(device_id = %device.device_id, job_id, %error,
                              "core API failed on a job report; keeping the channel, not acking");
                        Ok(None)
                    }
                }
            }
            EdgeFrame::Ack(ack) => {
                if let Err(error) = self.core.ack(&device.device_id, *ack.seq).await {
                    self.metrics.record_job_event("ack_error");
                    warn!(device_id = %device.device_id, seq = *ack.seq, %error,
                          "core API failed on an ack; the job may be re-delivered on resume");
                }
                Ok(None)
            }
            EdgeFrame::Heartbeat(_) => Ok(None),
            EdgeFrame::ApprovalRequest(request) => {
                let job_id = request.job_id.to_string();
                warn!(
                    device_id = %device.device_id,
                    job_id,
                    level = %request.level,
                    "approval mirroring is not enabled: rejecting (fail closed)"
                );
                let seq = match self.core.next_seq(&device.device_id).await {
                    Ok(seq) => seq,
                    Err(error) => {
                        // No number ⇒ no frame: an un-numbered or locally
                        // numbered result is what D-6 was. The host's own
                        // approval timeout resolves the job.
                        self.metrics.record_job_event("seq_error");
                        warn!(device_id = %device.device_id, job_id, %error,
                              "could not number the approval result; not sent");
                        return Ok(None);
                    }
                };
                self.metrics.record_job_event("approval_rejected");
                Ok(Some(with_seq(
                    approval_rejected_frame(
                        &job_id,
                        request.decision_hash.as_ref().map(|h| h.to_string()),
                    )?,
                    seq,
                )))
            }
            other => Err(ChannelError::Protocol(format!(
                "a device may not send `{}`",
                frame_name(&other)
            ))),
        }
    }
}

fn frame_name(frame: &EdgeFrame) -> &'static str {
    match frame {
        EdgeFrame::Challenge(_) => "challenge",
        EdgeFrame::Auth(_) => "auth",
        EdgeFrame::Hello(_) => "hello",
        EdgeFrame::Job(_) => "job",
        EdgeFrame::Ack(_) => "ack",
        EdgeFrame::Heartbeat(_) => "heartbeat",
        EdgeFrame::PolicyPack(_) => "policy_pack",
        EdgeFrame::ApprovalRequest(_) => "approval_request",
        EdgeFrame::ApprovalResult(_) => "approval_result",
        EdgeFrame::Revoke(_) => "revoke",
    }
}

/// Wait for the `auth` frame and return what it carries — the signature and the
/// host's sequence marks (A6), which the resume needs.
async fn read_auth(
    stream: &mut (impl StreamExt<Item = Result<Message, axum::Error>> + Unpin),
) -> Result<AuthProof, ChannelError> {
    while let Some(message) = stream.next().await {
        match message.map_err(|error| ChannelError::Protocol(error.to_string()))? {
            Message::Text(text) => {
                let frame: EdgeFrame = serde_json::from_str(&text)
                    .map_err(|error| ChannelError::Protocol(error.to_string()))?;
                return match frame {
                    EdgeFrame::Auth(auth) => Ok(AuthProof {
                        sig: auth.sig.to_string(),
                        last_seq_in: auth.last_seq_in.map(|seq| *seq),
                        last_seq_out: auth.last_seq_out.map(|seq| *seq),
                    }),
                    other => Err(ChannelError::Protocol(format!(
                        "expected `auth`, got `{}`",
                        frame_name(&other)
                    ))),
                };
            }
            Message::Close(_) => return Err(ChannelError::Auth(AuthError::TokenMissing)),
            _ => continue,
        }
    }
    Err(ChannelError::Timeout)
}

pub(crate) fn version() -> Result<EdgeFrameVersion, ChannelError> {
    EdgeFrameVersion::try_from(PROTOCOL_VERSION)
        .map_err(|error| ChannelError::Protocol(error.to_string()))
}

pub(crate) fn challenge_frame(nonce: &str, lease_hint: &str) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Challenge(EdgeFrameChallenge {
        v: version()?,
        t: EdgeFrameChallengeT::Challenge,
        nonce: nonce
            .parse()
            .map_err(|_| ChannelError::Protocol("minted an invalid nonce".to_owned()))?,
        lease_hint: Some(lease_hint.to_owned()),
    }))
}

pub(crate) fn hello_frame(
    lease_id: &str,
    policy_pack: Option<PolicyPack>,
    resume_from: u64,
) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Hello(EdgeFrameHello {
        v: version()?,
        t: EdgeFrameHelloT::Hello,
        lease_id: lease_id
            .parse()
            .map_err(|_| ChannelError::Protocol("minted an invalid lease id".to_owned()))?,
        // The pack the core published for this machine, signed by the Edge
        // signing key and verified by the host against the key pinned at
        // pairing. `None` is the fail-closed value — the machine denies every
        // job — and is what a machine with no published policy must receive:
        // the gateway has no key and so cannot invent one.
        policy_pack,
        // Where the core says the machine→server stream resumes — never a
        // constant: a hard-coded 0 told the host to re-send everything (D-6).
        resume_from: Some(EdgeFrameSeq(resume_from)),
        server_time: Some(Utc::now()),
    }))
}

/// `approval_result{rejected}` for a job whose enforcer asked for a person.
///
/// `seq` is filled in by the caller ([`with_seq`]) with a number the core
/// issued (`POST /internal/edge/devices/{id}/seq`): the sequence is per machine,
/// not per connection.
pub(crate) fn approval_rejected_frame(
    job_id: &str,
    decision_hash: Option<String>,
) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::ApprovalResult(EdgeFrameApprovalResult {
        v: version()?,
        t: EdgeFrameApprovalResultT::ApprovalResult,
        seq: EdgeFrameSeq(0),
        job_id: job_id
            .parse()
            .map_err(|_| ChannelError::Protocol("invalid job id".to_owned()))?,
        decision: EdgeFrameApprovalResultDecision::Rejected,
        decided_by: None,
        decided_at: Some(Utc::now()),
        human_task_id: None,
        // Echoed back: the host refuses a result whose hash does not match the
        // request it raised, and a rejection is no exception.
        decision_hash: decision_hash.and_then(|hash| hash.parse().ok()),
        reason: Some(
            "Chưa bật duyệt trên máy cho bước này — hãy chạy lại sau khi được cấp quyền."
                .to_owned(),
        ),
    }))
}

/// Stamp a core-issued sequence onto an outbound frame.
///
/// Only the frames that carry a `seq` are touched; `challenge`, `hello` and
/// `revoke` have none in the contract, so this is a no-op for them rather than
/// a panic or a silently-dropped field.
pub(crate) fn with_seq(frame: EdgeFrame, seq: u64) -> EdgeFrame {
    match frame {
        EdgeFrame::ApprovalResult(mut result) => {
            result.seq = EdgeFrameSeq(seq);
            EdgeFrame::ApprovalResult(result)
        }
        EdgeFrame::Job(mut job) => {
            job.seq = EdgeFrameSeq(seq);
            EdgeFrame::Job(job)
        }
        other => other,
    }
}

pub(crate) fn job_frame(seq: u64, job: EdgeJob) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Job(EdgeFrameJob {
        v: version()?,
        t: EdgeFrameJobT::Job,
        seq: EdgeFrameSeq(seq),
        job,
        evidence_manifest: None,
    }))
}

pub(crate) fn policy_pack_frame(seq: u64, pack: PolicyPack) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::PolicyPack(EdgeFramePolicyPack {
        v: version()?,
        t: EdgeFramePolicyPackT::PolicyPack,
        seq: EdgeFrameSeq(seq),
        // Whole, as published: the host verifies the signature over it.
        policy_pack: pack,
    }))
}

/// `ack{seq}` for a machine→server frame the core has ruled on.
pub(crate) fn ack_frame(seq: u64, job_id: Option<&str>) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Ack(EdgeFrameAck {
        v: version()?,
        t: EdgeFrameAckT::Ack,
        seq: EdgeFrameSeq(seq),
        job_id: job_id
            .map(str::parse)
            .transpose()
            .map_err(|_| ChannelError::Protocol("invalid job id".to_owned()))?,
    }))
}

pub(crate) fn revoke_frame(device_id: &str, kid: &str) -> Result<EdgeFrame, ChannelError> {
    Ok(EdgeFrame::Revoke(EdgeFrameRevoke {
        v: version()?,
        t: EdgeFrameRevokeT::Revoke,
        device_id: device_id
            .parse()
            .map_err(|_| ChannelError::Protocol("invalid device id".to_owned()))?,
        // Never empty: the machine keys its secret wipe on this value.
        kid: (if kid.is_empty() { "unknown" } else { kid })
            .parse()
            .map_err(|_| ChannelError::Protocol("invalid credential id".to_owned()))?,
        reason: Some("device revoked".to_owned()),
    }))
}

async fn send(
    sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
    frame: EdgeFrame,
) -> Result<(), ChannelError> {
    let text =
        serde_json::to_string(&frame).map_err(|error| ChannelError::Protocol(error.to_string()))?;
    sink.send(Message::Text(text.into()))
        .await
        .map_err(|error| ChannelError::Protocol(error.to_string()))
}

/// Say why, then hang up. Best-effort: a socket that is already gone cannot be
/// told anything, and that is not a new failure to report.
async fn close(
    sink: &mut (impl SinkExt<Message, Error = axum::Error> + Unpin),
    error: &ChannelError,
) {
    let (code, label) = error.close();
    let _ = sink
        .send(Message::Close(Some(CloseFrame {
            code,
            reason: label.into(),
        })))
        .await;
    let _ = sink.close().await;
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Every frame this service sends must round-trip through the published
    /// contract — that is what lets the Cowork host parse it with generated
    /// types instead of a hand-written struct.
    #[test]
    fn every_outbound_frame_round_trips_through_the_contract() {
        let frames = [
            challenge_frame("nonce-0123456789abcdef", "lease_abc").expect("challenge"),
            hello_frame("lease_abc", None, 0).expect("hello"),
            revoke_frame("dev_0123456789abcdef", "fp_0123").expect("revoke"),
            ack_frame(5, Some("ej_0123456789abcdef")).expect("ack"),
            policy_pack_frame(
                6,
                serde_json::from_value(policy_pack_fixture()).expect("a valid pack"),
            )
            .expect("policy_pack"),
        ];
        for frame in frames {
            let text = serde_json::to_string(&frame).expect("must serialise");
            let parsed: EdgeFrame =
                serde_json::from_str(&text).expect("must parse back as a contract frame");
            assert_eq!(frame_name(&parsed), frame_name(&frame), "{text}");
        }
    }

    #[test]
    fn the_challenge_binds_the_lease_hint_so_a_proof_cannot_be_replayed() {
        let frame = challenge_frame("nonce-0123456789abcdef", "lease_abc").expect("challenge");
        let text = serde_json::to_string(&frame).expect("must serialise");
        assert!(text.contains("\"lease_hint\":\"lease_abc\""), "{text}");
        assert!(text.contains("\"t\":\"challenge\""), "{text}");
        assert!(text.contains("\"v\":1"), "{text}");
    }

    /// `hello.resume_from` is the core's answer, never a constant (D-6).
    #[test]
    fn hello_resumes_from_the_value_the_core_gave() {
        let value = serde_json::to_value(hello_frame("lease_abc", None, 9).expect("hello"))
            .expect("must serialise");
        assert_eq!(value["resume_from"], 9, "{value}");
    }

    /// The host acks frame N and the push carries the pack whole and numbered.
    #[test]
    fn an_ack_names_the_frame_and_a_policy_push_carries_the_whole_pack() {
        let ack = serde_json::to_value(ack_frame(5, Some("ej_0123456789abcdef")).expect("ack"))
            .expect("must serialise");
        assert_eq!(ack["t"], "ack");
        assert_eq!(ack["seq"], 5);
        assert_eq!(ack["job_id"], "ej_0123456789abcdef");

        let pack = serde_json::from_value(policy_pack_fixture()).expect("a valid pack");
        let push = serde_json::to_value(policy_pack_frame(6, pack).expect("push"))
            .expect("must serialise");
        assert_eq!(push["t"], "policy_pack");
        assert_eq!(push["seq"], 6);
        assert_eq!(push["policy_pack"], policy_pack_fixture());
    }

    /// `null` is the fail-closed value: the machine denies every job until a
    /// signed pack arrives.
    #[test]
    fn hello_ships_no_policy_pack_rather_than_an_empty_one() {
        let frame = hello_frame("lease_abc", None, 0).expect("hello");
        let value = serde_json::to_value(&frame).expect("must serialise");
        assert!(value.get("policy_pack").is_none(), "{value}");
    }

    /// A pack the core published must travel **whole** in `hello`: the host
    /// verifies the signature over the canonical JSON, so a field the gateway
    /// re-shaped or dropped would fail verification and deny every job.
    #[test]
    fn hello_carries_the_published_pack_byte_for_byte() {
        let pack: PolicyPack = serde_json::from_value(policy_pack_fixture())
            .expect("the fixture must be a valid pack");

        let frame = hello_frame("lease_abc", Some(pack), 0).expect("hello");
        let value = serde_json::to_value(&frame).expect("must serialise");
        let shipped = value.get("policy_pack").expect("the pack must travel");

        assert_eq!(shipped, &policy_pack_fixture());
    }

    /// The enforcer asking for a person is answered, not ignored and not fatal:
    /// a silent gateway leaves the host waiting forever, and closing the socket
    /// would lose the channel over a frame the contract explicitly allows.
    #[test]
    fn an_approval_request_is_answered_with_a_rejection_and_the_hash_is_echoed() {
        let hash = "a".repeat(64);
        let frame = approval_rejected_frame("ej_0123456789abcdef", Some(hash.clone()))
            .expect("approval_result");
        let stamped = with_seq(frame, 9);
        let text = serde_json::to_string(&stamped).expect("must serialise");

        assert!(text.contains("\"t\":\"approval_result\""), "{text}");
        assert!(text.contains("\"decision\":\"rejected\""), "{text}");
        assert!(text.contains("\"seq\":9"), "{text}");
        assert!(
            text.contains(&format!("\"decision_hash\":\"{hash}\"")),
            "{text}"
        );
        // It is a contract frame, not a bespoke body.
        let parsed: EdgeFrame = serde_json::from_str(&text).expect("must parse back");
        assert_eq!(frame_name(&parsed), "approval_result");
    }

    /// A frame with no `seq` in the contract must pass through untouched rather
    /// than gaining a field the schema forbids.
    #[test]
    fn stamping_a_sequence_leaves_a_frame_that_has_none_alone() {
        let hello = hello_frame("lease_abc", None, 0).expect("hello");
        let before = serde_json::to_string(&hello).expect("must serialise");

        let after = serde_json::to_string(&with_seq(hello, 7)).expect("must serialise");

        assert_eq!(before, after);
    }

    /// Minimal but schema-valid pack: every required member, nothing more.
    fn policy_pack_fixture() -> serde_json::Value {
        serde_json::json!({
            "policy_version": 1,
            "issued_at": "2026-10-17T00:00:00Z",
            "expires_at": "2026-10-18T00:00:00Z",
            "tenant_id": "fptshop",
            "scope": {"user_sub": "finance.lead", "device_id": "dev_0123456789abcdef"},
            "grants": [],
            "allowlist": {"origins": ["https://example.gov.vn"], "apps": []},
            "max_level": 2,
            "approval": {
                "write_effects": "ask",
                "allow_vision_fallback": false,
                "overlay_timeout_s": 120
            },
            "rules": [],
            "signature": {"alg": "Ed25519", "kid": "edge-1", "sig": "c2ln"}
        })
    }

    #[test]
    fn a_revoke_frame_always_names_a_credential() {
        let frame = revoke_frame("dev_0123456789abcdef", "").expect("revoke");
        let text = serde_json::to_string(&frame).expect("must serialise");
        assert!(text.contains("\"kid\":\"unknown\""), "{text}");
    }

    #[test]
    fn a_malformed_device_id_cannot_be_put_into_a_frame() {
        assert!(revoke_frame("not-a-device", "fp").is_err());
    }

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
        ];
        for (error, code, label) in cases {
            assert_eq!(error.close(), (code, label), "{error}");
        }
    }

    /// A job body is the generated type, so the field set is the contract's.
    #[test]
    fn a_job_frame_carries_the_contract_job_body_unchanged() {
        let job: EdgeJob = serde_json::from_value(serde_json::json!({
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "tai-bang-ke",
            "kind": "replay_web",
            "payload": {"recording_id": "rec_demo"},
            "status": "leased",
            "timeout_at": "2026-10-18T06:00:00Z"
        }))
        .expect("the fixture must be a valid job");

        let frame = job_frame(7, job).expect("job frame");
        let text = serde_json::to_string(&frame).expect("must serialise");

        assert!(text.contains("\"seq\":7"), "{text}");
        assert!(
            text.contains("\"job_id\":\"ej_0123456789abcdef\""),
            "{text}"
        );
        let parsed: EdgeFrame = serde_json::from_str(&text).expect("must parse back");
        assert_eq!(frame_name(&parsed), "job");
    }

    /// The reason `jobs.to_wire` exists on the Python side: the generated job
    /// type is `deny_unknown_fields`, so a row carrying server-only columns
    /// cannot be forwarded at all.
    #[test]
    fn a_job_with_a_server_only_column_is_refused_at_the_boundary() {
        let outcome = serde_json::from_value::<EdgeJob>(serde_json::json!({
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "s1",
            "kind": "replay_web",
            "payload": {},
            "status": "queued",
            "timeout_at": "2026-10-18T06:00:00Z",
            "lease_pod": "agentos-edge-gateway-0"
        }));
        assert!(outcome.is_err(), "lease_pod must not be accepted");
    }

    #[test]
    fn a_job_kind_outside_the_contract_is_refused() {
        // `op` was removed on purpose: there is no interpreter on a user's
        // machine (B 2026-10-14 §3).
        let outcome = serde_json::from_value::<EdgeJob>(serde_json::json!({
            "job_id": "ej_0123456789abcdef",
            "run_id": "run_1",
            "step_id": "s1",
            "kind": "op",
            "payload": {},
            "status": "queued",
            "timeout_at": "2026-10-18T06:00:00Z"
        }));
        assert!(outcome.is_err(), "`op` must not be a job kind");
    }
}
