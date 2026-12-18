//! The device channel — this machine dials **out** and stays attached.
//!
//! The server never opens a port into a user's machine (ADR-0066), so the shape
//! is: connect, prove possession of the device key, receive a lease, then take
//! work until the socket drops; reconnect with backoff and resume from where
//! the sequence left off.
//!
//! ```text
//!   ──▶ GET /edge/connect  (Authorization: Bearer <device_credential>)
//!   ◀── challenge { nonce, lease_hint }
//!   ──▶ auth      { sig = Ed25519(nonce ‖ lease_hint), last_seq_in, last_seq_out }
//!   ◀── hello     { lease_id, policy_pack, resume_from }
//!       … job / policy_pack / approval_result / revoke  ⇄  ack / heartbeat / job
//! ```
//!
//! Decisions worth naming:
//!
//! * **The WebSocket rides the host's one `reqwest::Client`** ([`connect`]), so
//!   the TLS posture and the sandbox DNS pin in `http.rs` apply unchanged. A
//!   second WebSocket stack with its own rustls config would be a second
//!   security policy to review.
//! * **A frame is parsed into the generated contract types before it is acted
//!   on** ([`parse_frame`]), so an id that does not match its pattern, or an
//!   unknown member, is refused at the boundary. The `t` field is read first
//!   purely to turn serde's "did not match any variant" into a named reason.
//! * **Duplicates are dropped, not errors** ([`SeqTracker`]): a frame at or
//!   below the high-water mark has already been handled, which is exactly what
//!   a resumed connection replays. The mark is also kept on disk
//!   ([`crate::journal`]), so a frame replayed after the app was *restarted* is
//!   still recognised instead of being done twice.
//! * **An `ack` is a promise, not a receipt** ([`ack_frame`]): the server
//!   retires its outbox entry on it, so it is sent only after the frame is on
//!   disk and `fsync`ed.
//! * **Backoff is capped and jittered** ([`backoff_delay`]). Jitter matters at
//!   the fleet level: a gateway restart otherwise brings every machine back in
//!   the same second — and the server side cannot spread them, because
//!   revocation rides in the presence reply and that branch stays fail-closed
//!   (gateway `channel.rs::pump`).

use std::time::Duration;

use futures_util::{SinkExt, StreamExt as _};
use reqwest_websocket::{Message, Upgrade as _, WebSocket};

use crate::contracts::EdgeFrame;
use crate::device::{DeviceKey, channel_url};
use crate::http::{CoreClient, HttpError};

/// Heartbeat period. Short enough to hold a lease and to keep a proxy from
/// idling the connection out, long enough not to be chatter.
pub const HEARTBEAT_PERIOD: Duration = Duration::from_secs(20);

/// First reconnect delay.
pub const BACKOFF_BASE: Duration = Duration::from_secs(1);

/// Reconnect delay ceiling. A machine that was asleep for an hour must come
/// back within half a minute of waking, not after an exponential eternity.
pub const BACKOFF_MAX: Duration = Duration::from_secs(30);

/// Largest frame this host will accept. Frames carry references, never bytes.
pub const MAX_FRAME_BYTES: usize = 512 * 1024;

/// Protocol version every frame carries.
pub const FRAME_VERSION: u64 = 1;

/// Failures of the channel.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum EdgeError {
    #[error("edge_transport:{0}")]
    Transport(String),
    /// A frame that is not part of the contract.
    #[error("edge_frame_invalid:{0}")]
    Frame(String),
    /// The handshake did not go as the contract says.
    #[error("edge_handshake:{0}")]
    Handshake(String),
    /// The credential was refused: before the upgrade (401), or by a close code.
    #[error("edge_rejected:{0}")]
    Rejected(u16),
    #[error("edge_frame_too_large:{0}")]
    TooLarge(usize),
    /// The gateway refused the upgrade because this machine is revoked or is
    /// not its owner's any more (403 + `X-Edge-Refusal`, see [`refusal`]). Not
    /// a retry case: the credential is dead (A5/M1).
    #[error("edge_revoked:{0}")]
    Revoked(&'static str),
    #[error("{0}")]
    Http(#[from] HttpError),
}

impl EdgeError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::Transport(_) => "edge_transport",
            Self::Frame(_) => "edge_frame_invalid",
            Self::Handshake(_) => "edge_handshake",
            Self::Rejected(_) => "edge_rejected",
            Self::TooLarge(_) => "edge_frame_too_large",
            Self::Revoked(_) => "edge_revoked",
            Self::Http(inner) => inner.code(),
        }
    }

    /// `true` when the gateway said this machine is revoked: the caller must
    /// forget the link and key, not merely stop dialling.
    pub fn is_revocation(&self) -> bool {
        matches!(self, Self::Revoked(_))
    }

    /// `true` when retrying is pointless until something changes: the device was
    /// rejected (4001 bad signature / 4003 not active), so a reconnect loop
    /// would hammer the gateway with the same refusal.
    pub fn is_terminal(&self) -> bool {
        matches!(self, Self::Rejected(4001 | 4003) | Self::Revoked(_))
    }
}

/// Close codes the gateway uses, per `edge-frame.schema.json`.
pub const CLOSE_BAD_SIGNATURE: u16 = 4001;
pub const CLOSE_NOT_ACTIVE: u16 = 4003;

/// Header the gateway sets on a pre-upgrade 403 to say WHY it refused.
pub const REFUSAL_HEADER: &str = "x-edge-refusal";

/// Reads a refused upgrade: `Some(reason)` when the gateway said this machine is
/// revoked or no longer its owner's (`403` + `X-Edge-Refusal: revoked|not_owner`).
///
/// Everything else is `None` and stays retryable — in particular `401` (a token the gateway
/// could not read is not a verdict on the machine) and a `403` with `unknown` or no header.
pub fn refusal(status: u16, header: Option<&str>) -> Option<&'static str> {
    if status != 403 {
        return None;
    }
    match header.map(str::trim) {
        Some("revoked") => Some("revoked"),
        Some("not_owner") => Some("not_owner"),
        _ => None,
    }
}

/// One inbound frame, typed **and** as it was received.
///
/// The raw value is kept because a policy pack's signature covers the bytes the
/// server signed, and re-serialising the generated struct does not reproduce
/// them (B-7: `PolicyPackScope` drops `null` members). Everything else acts on
/// the typed frame.
#[derive(Debug, Clone)]
pub struct Inbound {
    pub frame: EdgeFrame,
    pub raw: serde_json::Value,
}

impl Inbound {
    /// The `policy_pack` member as received, for `hello` and `policy_pack`
    /// frames. `None` when absent or `null` — which on a `hello` means "no
    /// valid policy" (A4).
    pub fn policy_pack(&self) -> Option<&serde_json::Value> {
        self.raw.get("policy_pack").filter(|pack| !pack.is_null())
    }
}

/// Per-direction sequence bookkeeping.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct SeqTracker {
    /// Highest sequence accepted from the server.
    pub last_in: u64,
    /// Highest sequence this device has sent.
    pub last_out: u64,
}

impl SeqTracker {
    /// `true` when `seq` is newer than anything taken so far. Read-only: the
    /// frame is only *taken* once it is durably written ([`Self::accept_in`]).
    pub fn would_accept(&self, seq: u64) -> bool {
        seq > self.last_in
    }

    /// Records an inbound sequence. `false` means "already seen — drop it".
    pub fn accept_in(&mut self, seq: u64) -> bool {
        if !self.would_accept(seq) {
            return false;
        }
        self.last_in = seq;
        true
    }

    /// The next sequence to send.
    pub fn next_out(&mut self) -> u64 {
        self.last_out += 1;
        self.last_out
    }

    /// Rewinds the outbound counter after a resume, so the server's
    /// `resume_from` decides what this device re-sends.
    pub fn resume_from(&mut self, seq: u64) {
        self.last_out = seq;
    }
}

/// Reconnect delay for an attempt number, with jitter.
///
/// Exponential from [`BACKOFF_BASE`], capped at [`BACKOFF_MAX`], then up to 25%
/// of jitter **subtracted** so a fleet does not reconnect in lockstep after a
/// gateway restart. Jitter only ever shortens the wait: adding to a capped
/// value would mean [`BACKOFF_MAX`] is not actually a maximum, and a machine
/// waking from sleep would come back later than the ceiling promises.
/// Attempt 0 is the first retry.
pub fn backoff_delay(attempt: u32) -> Duration {
    let exponential = BACKOFF_BASE
        .checked_mul(2u32.saturating_pow(attempt.min(16)))
        .unwrap_or(BACKOFF_MAX)
        .min(BACKOFF_MAX);
    let millis = exponential.as_millis() as u64;
    let spread = millis / 4;
    if spread == 0 {
        return exponential;
    }
    let mut raw = [0u8; 8];
    rand::fill(&mut raw);
    let reduction = u64::from_le_bytes(raw) % (spread + 1);
    Duration::from_millis(millis.saturating_sub(reduction))
}

/// Bytes signed in the `auth` frame: `nonce ‖ lease_hint`.
///
/// `lease_hint` is omitted when the server did not send one (handoff assumption
/// A-1). Named so there is exactly one place to change if the server's
/// concatenation differs.
pub fn auth_payload(nonce: &str, lease_hint: Option<&str>) -> Vec<u8> {
    let mut payload = nonce.as_bytes().to_vec();
    if let Some(hint) = lease_hint {
        payload.extend_from_slice(hint.as_bytes());
    }
    payload
}

/// Parses one inbound frame, naming the type that failed.
///
/// Reads `t` first on purpose: the generated `EdgeFrame` is `#[serde(untagged)]`,
/// so a malformed `job` would otherwise come back as "data did not match any
/// variant of untagged enum EdgeFrame" — true, but useless in a support bundle.
pub fn parse_frame(text: &str) -> Result<EdgeFrame, EdgeError> {
    parse_inbound(text).map(|inbound| inbound.frame)
}

/// [`parse_frame`], keeping the raw value alongside the typed frame.
pub fn parse_inbound(text: &str) -> Result<Inbound, EdgeError> {
    if text.len() > MAX_FRAME_BYTES {
        return Err(EdgeError::TooLarge(text.len()));
    }
    let value: serde_json::Value =
        serde_json::from_str(text).map_err(|_| EdgeError::Frame("json".into()))?;
    let kind = value
        .get("t")
        .and_then(|v| v.as_str())
        .ok_or_else(|| EdgeError::Frame("t_missing".into()))?
        .to_string();
    match value.get("v").and_then(|v| v.as_u64()) {
        Some(FRAME_VERSION) => {}
        other => {
            return Err(EdgeError::Frame(format!(
                "version:{}",
                other.map(|v| v.to_string()).unwrap_or("missing".into())
            )));
        }
    }
    let frame = serde_json::from_value(value.clone())
        .map_err(|_| EdgeError::Frame(format!("shape:{kind}")))?;
    Ok(Inbound { frame, raw: value })
}

/// Builds the `auth` frame.
pub fn auth_frame(
    key: &DeviceKey,
    nonce: &str,
    lease_hint: Option<&str>,
    seq: &SeqTracker,
) -> serde_json::Value {
    serde_json::json!({
        "v": FRAME_VERSION,
        "t": "auth",
        "sig": key.sign_b64(&auth_payload(nonce, lease_hint)),
        "last_seq_in": seq.last_in,
        "last_seq_out": seq.last_out,
    })
}

/// Builds an `ack` for a sequence this device durably took.
///
/// "Durably" is the whole content of the frame: the contract says an
/// unacknowledged frame stays in the per-device outbox, so this host may only
/// send one **after** the frame survives a crash — the job is in
/// [`crate::journal`] and `fsync`ed, and so is the sequence mark. The ordering
/// lives in [`crate::supervisor::take_durably_then_ack`]; `job_id` is set when
/// the acknowledgement is about one job's frame, which is what makes a support
/// bundle readable.
pub fn ack_frame(seq: u64, job_id: Option<&str>) -> serde_json::Value {
    serde_json::json!({
        "v": FRAME_VERSION,
        "t": "ack",
        "seq": seq,
        "job_id": job_id,
    })
}

/// Builds a `heartbeat`.
pub fn heartbeat_frame(jobs_in_flight: u64) -> serde_json::Value {
    serde_json::json!({
        "v": FRAME_VERSION,
        "t": "heartbeat",
        "sent_at": chrono::Utc::now().to_rfc3339(),
        "jobs_in_flight": jobs_in_flight,
    })
}

/// Builds a `job` frame carrying a report back to the server.
pub fn job_frame(
    seq: u64,
    job: &crate::contracts::EdgeJob,
) -> Result<serde_json::Value, EdgeError> {
    Ok(serde_json::json!({
        "v": FRAME_VERSION,
        "t": "job",
        "seq": seq,
        "job": serde_json::to_value(job).map_err(|e| EdgeError::Frame(e.to_string()))?,
    }))
}

/// What a person is being asked to allow. One struct rather than ten
/// positional arguments, so a caller cannot silently swap `summary` and
/// `decision_hash` — both are strings on the wire.
pub struct ApprovalAsk<'a> {
    pub job_id: &'a str,
    pub kind: &'a crate::contracts::EdgeJobKind,
    /// Delegation level of the step (L0–L5).
    pub level: u8,
    pub effect: &'a crate::contracts::EdgeFrameEffect,
    /// One line in the user's language, e.g. "Cho phép ghi tệp trên máy?".
    pub summary: &'a str,
    pub paths: &'a [String],
    pub origin: Option<&'a str>,
    /// [`crate::enforcer::decision_hash`] — binds the answer to the rules that
    /// were in force when it was asked.
    pub decision_hash: &'a str,
    pub expires_at: chrono::DateTime<chrono::Utc>,
}

/// Builds an `approval_request` the gateway mirrors as a human task.
pub fn approval_request_frame(
    seq: u64,
    ask: &ApprovalAsk<'_>,
) -> Result<serde_json::Value, EdgeError> {
    Ok(serde_json::json!({
        "v": FRAME_VERSION,
        "t": "approval_request",
        "seq": seq,
        "job_id": ask.job_id,
        "kind": serde_json::to_value(ask.kind).map_err(|e| EdgeError::Frame(e.to_string()))?,
        "level": ask.level,
        "effect": serde_json::to_value(ask.effect).map_err(|e| EdgeError::Frame(e.to_string()))?,
        "summary": ask.summary,
        "paths": ask.paths,
        "origin": ask.origin,
        "decision_hash": ask.decision_hash,
        "expires_at": ask.expires_at.to_rfc3339(),
    }))
}

/// Opens the WebSocket.
///
/// The `wss://` URL is converted to `https://` for the upgrade request so the
/// call goes through the host's existing client — see the module note.
pub async fn connect(
    core: &CoreClient,
    gateway: &url::Url,
    device_id: &str,
    device_credential: &str,
) -> Result<WebSocket, EdgeError> {
    let http_url = channel_url(gateway, device_id)?;
    let response = core
        .shared()
        .get(http_url)
        .bearer_auth(device_credential)
        .upgrade()
        .send()
        .await
        .map_err(|e| EdgeError::Transport(describe(&e)))?;
    // Read before `into_websocket`, which drops the header that says why.
    let header = response
        .headers()
        .get(REFUSAL_HEADER)
        .and_then(|value| value.to_str().ok());
    if let Some(reason) = refusal(response.status().as_u16(), header) {
        return Err(EdgeError::Revoked(reason));
    }
    if response.status() == reqwest::StatusCode::UNAUTHORIZED {
        return Err(EdgeError::Rejected(401)); // retried, and the person is told (#3303)
    }
    response
        .into_websocket()
        .await
        .map_err(|e| EdgeError::Transport(describe(&e)))
}

/// Sends one JSON frame on anything that accepts WebSocket messages.
///
/// Generic over the sink rather than taking `&mut WebSocket` so that the *order*
/// the channel does things in — write the job down, **then** ack it
/// ([`crate::supervisor::take_durably_then_ack`]) — can be driven by a test with
/// a recording sink instead of asserted in a comment. The gateway's own
/// `channel.rs::send` takes the same shape for the same reason.
pub async fn send_frame_on<S>(sink: &mut S, frame: &serde_json::Value) -> Result<(), EdgeError>
where
    S: SinkExt<Message, Error = reqwest_websocket::Error> + Unpin,
{
    let text = serde_json::to_string(frame).map_err(|e| EdgeError::Frame(e.to_string()))?;
    if text.len() > MAX_FRAME_BYTES {
        return Err(EdgeError::TooLarge(text.len()));
    }
    sink.send(Message::Text(text))
        .await
        .map_err(|e| EdgeError::Transport(describe(&e)))
}

/// Reads the next **frame**, answering pings and skipping non-text messages.
///
/// `Ok(None)` is a clean close. A close frame carrying a rejection code is an
/// error, so the reconnect loop can tell "the gateway went away" from "this
/// device is not welcome".
///
/// Generic over the stream so the channel loop can be driven by a test.
pub async fn next_frame<S>(socket: &mut S) -> Result<Option<Inbound>, EdgeError>
where
    S: futures_util::Stream<Item = Result<Message, reqwest_websocket::Error>> + Unpin,
{
    while let Some(message) = socket.next().await {
        match message.map_err(|e| EdgeError::Transport(describe(&e)))? {
            Message::Text(text) => return parse_inbound(&text).map(Some),
            // The contract is JSON text; binary is not part of it.
            Message::Binary(_) => return Err(EdgeError::Frame("binary".into())),
            Message::Close { code, .. } => {
                let code = u16::from(code);
                return match code {
                    CLOSE_BAD_SIGNATURE | CLOSE_NOT_ACTIVE => Err(EdgeError::Rejected(code)),
                    _ => Ok(None),
                };
            }
            // Keep-alives: handled at the transport level, nothing to surface.
            // The match is exhaustive over `Message`, so a new variant in a
            // future release fails the build here rather than being skipped.
            Message::Ping(_) | Message::Pong(_) => continue,
        }
    }
    Ok(None)
}

/// Runs the handshake and returns the `hello`, with its `policy_pack` member as
/// received (`None` when the gateway sent `null` — see [`Inbound::policy_pack`]).
pub async fn handshake<S>(
    socket: &mut S,
    key: &DeviceKey,
    seq: &mut SeqTracker,
) -> Result<(crate::contracts::EdgeFrameHello, Option<serde_json::Value>), EdgeError>
where
    S: futures_util::Stream<Item = Result<Message, reqwest_websocket::Error>>
        + SinkExt<Message, Error = reqwest_websocket::Error>
        + Unpin,
{
    let challenge = match next_frame(socket).await?.map(|inbound| inbound.frame) {
        Some(EdgeFrame::Challenge(challenge)) => challenge,
        Some(other) => {
            return Err(EdgeError::Handshake(format!(
                "expected_challenge_got:{}",
                frame_name(&other)
            )));
        }
        None => return Err(EdgeError::Handshake("closed_before_challenge".into())),
    };
    let frame = auth_frame(
        key,
        challenge.nonce.as_str(),
        challenge.lease_hint.as_deref(),
        seq,
    );
    send_frame_on(socket, &frame).await?;

    let Some(inbound) = next_frame(socket).await? else {
        return Err(EdgeError::Handshake("closed_before_hello".into()));
    };
    let pack = inbound.policy_pack().cloned();
    match inbound.frame {
        EdgeFrame::Hello(hello) => {
            if let Some(resume) = hello.resume_from.as_ref() {
                seq.resume_from(resume.0);
            }
            Ok((hello, pack))
        }
        other => Err(EdgeError::Handshake(format!(
            "expected_hello_got:{}",
            frame_name(&other)
        ))),
    }
}

/// The frame's `t` value, for log lines and handshake errors.
pub fn frame_name(frame: &EdgeFrame) -> &'static str {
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

/// Short, body-free description of a websocket error.
fn describe(err: &reqwest_websocket::Error) -> String {
    let rendered = err.to_string();
    rendered.chars().take(120).collect()
}

/// One structured line per channel event: no payload, no token.
pub fn observe(event: &str, detail: &str) {
    eprintln!("agentos_cowork_edge event={event} detail={detail}");
}

#[cfg(test)]
mod tests {
    use super::*;
    // Only the tests decode a signature back into bytes; the host side never
    // needs the Engine trait, so it is imported here rather than module-wide.
    use crate::keychain::MemorySecretStore;
    use base64::Engine as _;

    fn key() -> DeviceKey {
        DeviceKey::load_or_create(&MemorySecretStore::default()).expect("key")
    }

    #[test]
    fn a_duplicate_inbound_sequence_is_dropped_not_an_error() {
        // A resumed connection replays frames by design, so "already seen" must
        // be ordinary — treating it as an error would break every reconnect.
        let mut seq = SeqTracker::default();
        assert!(seq.accept_in(1));
        assert!(seq.accept_in(2));
        assert!(!seq.accept_in(2), "the same sequence twice is a duplicate");
        assert!(!seq.accept_in(1), "an older sequence is a duplicate");
        assert_eq!(seq.last_in, 2);
        assert!(seq.accept_in(3));
    }

    #[test]
    fn outbound_sequences_increase_and_resume_where_the_server_says() {
        let mut seq = SeqTracker::default();
        assert_eq!(seq.next_out(), 1);
        assert_eq!(seq.next_out(), 2);
        seq.resume_from(7);
        assert_eq!(seq.next_out(), 8);
    }

    #[test]
    fn backoff_grows_is_capped_and_is_jittered() {
        assert!(backoff_delay(0) <= BACKOFF_MAX);
        // Capped: a long sleep must not turn into an exponential eternity.
        for attempt in [6, 10, 16, 99] {
            assert!(
                backoff_delay(attempt) <= BACKOFF_MAX,
                "attempt {attempt} exceeded the cap"
            );
        }
        // Jittered: a fleet must not come back in the same second. Sampling the
        // same attempt must not always give the same answer.
        let samples: std::collections::HashSet<u128> =
            (0..32).map(|_| backoff_delay(5).as_millis()).collect();
        assert!(samples.len() > 1, "backoff must carry jitter");
        // And it stays inside the window [75% of the cap, the cap] — RED when
        // jitter is allowed to ADD, which would make BACKOFF_MAX not a maximum.
        for sample in samples {
            assert!(
                sample >= (BACKOFF_MAX.as_millis() * 3) / 4 && sample <= BACKOFF_MAX.as_millis(),
                "{sample} outside the jitter window"
            );
        }
        // Growth: the first retry is quick.
        assert!(backoff_delay(0) < Duration::from_secs(2));
    }

    #[test]
    fn a_fleet_reconnecting_after_one_restart_does_not_come_back_in_the_same_second() {
        // The premise is not hypothetical: the gateway's presence branch is
        // deliberately fail-closed (revocation travels in its reply, and
        // loosening it would break the ≤5 s promise), so one core API restart
        // drops EVERY attached machine at almost the same instant. Nothing on
        // the server spreads them out — this function is the only thing that
        // does, which is why the spread is pinned here as a FLEET property and
        // not only as "the value varies".
        const FLEET: usize = 50;
        // Attempt 5 is past the cap, so every machine would otherwise wait
        // exactly BACKOFF_MAX and arrive together.
        let waits: Vec<u128> = (0..FLEET).map(|_| backoff_delay(5).as_millis()).collect();
        let earliest = *waits.iter().min().expect("a fleet of 50");
        let latest = *waits.iter().max().expect("a fleet of 50");

        // RED when jitter is removed: every wait collapses onto the cap, the
        // spread becomes 0, and 50 laptops dial the gateway in one second.
        assert!(
            latest - earliest > 1_000,
            "reconnects spread over only {}ms — a fleet would arrive together \
             ({} distinct values)",
            latest - earliest,
            waits.iter().collect::<std::collections::HashSet<_>>().len()
        );
        // The spread stays inside the documented window: jitter only ever
        // SHORTENS the wait, so nobody comes back later than the ceiling
        // promises, and nobody stampedes immediately either.
        let floor = (BACKOFF_MAX.as_millis() * 3) / 4;
        for wait in &waits {
            assert!(
                *wait >= floor && *wait <= BACKOFF_MAX.as_millis(),
                "{wait}ms outside [{floor}, {}]",
                BACKOFF_MAX.as_millis()
            );
        }
        // And the spread is not one outlier: the fleet lands on many distinct
        // instants, which is what "giãn ra theo thời gian" means.
        let distinct = waits.iter().collect::<std::collections::HashSet<_>>().len();
        assert!(distinct > FLEET / 2, "only {distinct} distinct waits");
    }

    #[test]
    fn the_auth_signature_covers_the_nonce_and_the_lease_hint() {
        assert_eq!(auth_payload("nonce-1", Some("lease-9")), b"nonce-1lease-9");
        assert_eq!(auth_payload("nonce-1", None), b"nonce-1");

        let key = key();
        let mut seq = SeqTracker {
            last_in: 4,
            last_out: 9,
        };
        let frame = auth_frame(&key, "nonce-1", Some("lease-9"), &seq);
        assert_eq!(frame["t"], serde_json::json!("auth"));
        assert_eq!(frame["v"], serde_json::json!(1));
        assert_eq!(frame["last_seq_in"], serde_json::json!(4));
        assert_eq!(frame["last_seq_out"], serde_json::json!(9));
        // It is a real signature over those bytes, verifiable with the public key.
        let signature = ed25519_dalek::Signature::from_bytes(
            &crate::device::B64
                .decode(frame["sig"].as_str().unwrap())
                .unwrap()
                .try_into()
                .unwrap(),
        );
        crate::device::parse_verifying_key(&key.public_b64())
            .unwrap()
            .verify_strict(&auth_payload("nonce-1", Some("lease-9")), &signature)
            .expect("the gateway must be able to verify this");
        // The frame is contract-shaped.
        let parsed = parse_frame(&frame.to_string()).expect("auth is a contract frame");
        assert_eq!(frame_name(&parsed), "auth");
        let _ = seq.next_out();
    }

    #[test]
    fn every_outbound_frame_is_contract_shaped() {
        // RED when a frame is hand-built with a wrong member name: the gateway
        // rejects unknown members, so this would fail only in a live cluster.
        let ack = parse_frame(&ack_frame(3, Some("ej_9f1c2d3e")).to_string()).unwrap();
        assert_eq!(frame_name(&ack), "ack");
        let beat = parse_frame(&heartbeat_frame(2).to_string()).unwrap();
        assert_eq!(frame_name(&beat), "heartbeat");

        let job: crate::contracts::EdgeJob = serde_json::from_value(serde_json::json!({
            "job_id": "ej_9f1c2d3e4a5b",
            "run_id": "run_1",
            "step_id": "s1",
            "kind": "replay_web",
            "payload": {},
            "status": "succeeded",
            "timeout_at": "2026-10-17T09:00:00Z",
        }))
        .unwrap();
        let report = parse_frame(&job_frame(4, &job).unwrap().to_string()).unwrap();
        assert_eq!(frame_name(&report), "job");

        let approval = approval_request_frame(
            5,
            &ApprovalAsk {
                job_id: "ej_9f1c2d3e4a5b",
                kind: &crate::contracts::EdgeJobKind::FileWrite,
                level: 3,
                effect: &crate::contracts::EdgeFrameEffect::Write,
                summary: "Cho phép ghi tệp trên máy?",
                paths: &["/Users/an/Downloads/bao-cao.xlsx".to_string()],
                origin: None,
                decision_hash: &"a".repeat(64),
                expires_at: chrono::Utc::now(),
            },
        )
        .unwrap();
        assert_eq!(
            frame_name(&parse_frame(&approval.to_string()).unwrap()),
            "approval_request"
        );
    }

    #[test]
    fn an_inbound_frame_is_named_when_it_does_not_match_the_contract() {
        // A `job` with a malformed id must say so, not "no variant matched".
        let err = parse_frame(
            &serde_json::json!({ "v": 1, "t": "job", "seq": 1, "job": { "job_id": "nope" } })
                .to_string(),
        )
        .unwrap_err();
        assert_eq!(err.to_string(), "edge_frame_invalid:shape:job");

        for (raw, expected) in [
            ("not json", "edge_frame_invalid:json"),
            (r#"{"v":1}"#, "edge_frame_invalid:t_missing"),
            (r#"{"v":2,"t":"heartbeat"}"#, "edge_frame_invalid:version:2"),
            (r#"{"t":"heartbeat"}"#, "edge_frame_invalid:version:missing"),
        ] {
            assert_eq!(parse_frame(raw).unwrap_err().to_string(), expected);
        }
    }

    #[test]
    fn an_oversized_frame_is_refused() {
        let huge = format!(
            r#"{{"v":1,"t":"heartbeat","sent_at":"{}"}}"#,
            "x".repeat(MAX_FRAME_BYTES)
        );
        assert_eq!(
            parse_frame(&huge).unwrap_err().code(),
            "edge_frame_too_large"
        );
    }

    #[test]
    fn a_rejected_device_does_not_retry_forever() {
        // RED when is_terminal() stops covering 4001/4003: a machine with a bad
        // key or a revoked registration would hammer the gateway for ever.
        assert!(EdgeError::Rejected(CLOSE_BAD_SIGNATURE).is_terminal());
        assert!(EdgeError::Rejected(CLOSE_NOT_ACTIVE).is_terminal());
        // An ordinary drop IS retried.
        assert!(!EdgeError::Transport("connect".into()).is_terminal());
        assert!(!EdgeError::Rejected(1006).is_terminal());
    }

    #[test]
    fn a_refused_credential_is_retried_under_its_own_name() {
        // RED when it ends the link by itself, or reads like a network failure again: the
        // window tells the person to link this machine again by this code (#3303).
        let err = EdgeError::Rejected(401);
        assert!(!err.is_terminal() && !err.is_revocation());
        assert_eq!(err.code(), "edge_rejected");
    }

    #[test]
    fn only_a_403_naming_revoked_or_not_owner_is_a_revocation() {
        // A5/M1. RED when a refusal stops being recognised: the host keeps a
        // dead credential and redials for ever. RED the other way when 401 is
        // folded in: a token the gateway could not read would wipe the key.
        assert_eq!(refusal(403, Some("revoked")), Some("revoked"));
        assert_eq!(refusal(403, Some("not_owner")), Some("not_owner"));
        assert_eq!(refusal(403, Some("unknown")), None);
        assert_eq!(refusal(403, None), None);
        assert_eq!(refusal(401, Some("revoked")), None);
        assert_eq!(refusal(503, Some("revoked")), None);
        let err = EdgeError::Revoked("revoked");
        assert!(err.is_revocation());
        assert!(err.is_terminal(), "a revoked machine does not redial");
        assert_eq!(err.code(), "edge_revoked");
        assert!(!EdgeError::Transport("http 401".into()).is_revocation());
    }

    #[test]
    fn the_raw_policy_pack_is_kept_exactly_as_received() {
        // B-7. RED when `Inbound::policy_pack` is re-derived from the typed
        // frame: the null scope members vanish and the signature no longer
        // covers what is handed to the verifier.
        let pack = crate::policy::fixtures::sign(&crate::policy::fixtures::pack_body(
            3,
            crate::policy::fixtures::far_future(),
        ));
        let text = serde_json::json!({
            "v": 1, "t": "hello", "lease_id": "lease-1", "policy_pack": pack,
        })
        .to_string();
        let inbound = parse_inbound(&text).unwrap();
        assert_eq!(inbound.policy_pack(), Some(&pack));
        assert_eq!(
            inbound.policy_pack().unwrap()["scope"],
            serde_json::json!({ "user_sub": null, "device_id": null })
        );
        crate::policy::verify_pack(
            inbound.policy_pack().unwrap(),
            &crate::policy::fixtures::signing_key().verifying_key(),
            crate::policy::fixtures::now(),
        )
        .expect("the raw member verifies");
        // And `null` is "no pack", not a pack.
        let empty = parse_inbound(
            &serde_json::json!({ "v": 1, "t": "hello", "lease_id": "l", "policy_pack": null })
                .to_string(),
        )
        .unwrap();
        assert!(empty.policy_pack().is_none());
    }

    #[test]
    fn the_hello_frame_carries_the_policy_pack_and_the_resume_point() {
        let hello = parse_frame(
            &serde_json::json!({
                "v": 1, "t": "hello", "lease_id": "lease-1",
                "policy_pack": null, "resume_from": 11,
            })
            .to_string(),
        )
        .unwrap();
        match hello {
            EdgeFrame::Hello(hello) => {
                assert_eq!(hello.lease_id.as_str(), "lease-1");
                // Null means no valid policy, which denies every job.
                assert!(hello.policy_pack.is_none());
                assert_eq!(hello.resume_from.map(|s| s.0), Some(11));
            }
            other => panic!("expected hello, got {}", frame_name(&other)),
        }
    }
}
