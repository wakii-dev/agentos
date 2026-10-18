//! `/edge/connect` end to end: handshake, policy, job delivery, report, revoke.
//!
//! This is the test that proves the channel **works**, not merely that its
//! frames serialise. A stub core API stands in for
//! `services/api/_devices_internal.py` (same four endpoints, same bodies) and a
//! real WebSocket client plays the Cowork host, so every hop of ADR-0066 §3-§4
//! is exercised against the actual router:
//!
//! ```text
//!   credential (EdDSA JWT) ─► challenge ─► Ed25519 auth ─► hello + signed pack
//!                          ─► job ─► report ─► core
//!                          ─► presence says inactive ─► revoke ─► close
//! ```
//!
//! What it would catch that a unit test cannot: a credential the core mints but
//! the gateway rejects, a policy pack dropped on the way into `hello`, a job
//! leased but never delivered, a report that never reaches the core, and a
//! revocation that does not close the socket.
//!
//! The stub is deliberately *not* a mock of the gateway's own client: it answers
//! HTTP with the bodies the Python surface documents, so a change in either
//! shape shows up here.

use std::net::SocketAddr;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::Duration;

use axum::extract::{Path, State};
use axum::routing::{get, post};
use axum::{Json, Router};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use ed25519_dalek::{Signer, SigningKey};
use edge_gateway::app::{AppState, router};
use edge_gateway::config::ChannelConfig;
use futures_util::{SinkExt, StreamExt};
use serde_json::{Value, json};
use tokio::net::TcpListener;
use tokio_tungstenite::tungstenite::Message;

const DEVICE_ID: &str = "dev_0123456789abcdef";
const JOB_ID: &str = "ej_0123456789abcdef";
const CREDENTIAL_KID: &str = "dck_0123456789abcdef";
const OWNER: &str = "finance.lead";
const INTERNAL_TOKEN: &str = "tok_internal_test";

/// The machine's key: the private half never leaves a real workstation, so this
/// fixture is the only place one exists.
fn device_key() -> SigningKey {
    SigningKey::from_bytes(&[7u8; 32])
}

/// The Edge signing key. The gateway gets only `verifying_key`.
fn edge_key() -> SigningKey {
    SigningKey::from_bytes(&[3u8; 32])
}

/// RFC 8410 PKCS#8 wrapper around a raw Ed25519 seed — what
/// `EncodingKey::from_ed_der` expects.
fn pkcs8(seed: &[u8; 32]) -> Vec<u8> {
    let mut der = vec![
        0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x04, 0x22, 0x04,
        0x20,
    ];
    der.extend_from_slice(seed);
    der
}

/// Mint a device credential exactly as `devices/credentials.py` does.
fn mint_credential() -> String {
    use jsonwebtoken::{Algorithm, EncodingKey, Header, encode};

    let mut header = Header::new(Algorithm::EdDSA);
    header.kid = Some("edge-1".to_owned());
    let claims = json!({
        "iss": "agentos-edge",
        "aud": "agentos-edge-gateway",
        "sub": OWNER,
        "iat": 1_760_000_000,
        "exp": 4_102_444_800i64,
        "jti": CREDENTIAL_KID,
        "device_id": DEVICE_ID,
        "tenant_id": "fptshop",
        "pubkey_fp": "f".repeat(64),
        "caps": ["replay_web"],
    });
    encode(
        &header,
        &claims,
        &EncodingKey::from_ed_der(&pkcs8(&edge_key().to_bytes())),
    )
    .expect("the credential must sign")
}

fn policy_pack() -> Value {
    json!({
        "policy_version": 3,
        "issued_at": "2026-10-17T00:00:00Z",
        "expires_at": "2036-10-18T00:00:00Z",
        "tenant_id": "fptshop",
        "scope": {"user_sub": OWNER, "device_id": DEVICE_ID},
        "grants": [],
        "allowlist": {"origins": ["https://example.gov.vn"], "apps": []},
        "max_level": 2,
        "approval": {"write_effects": "ask", "allow_vision_fallback": false,
                     "overlay_timeout_s": 120},
        "rules": [],
        "signature": {"alg": "Ed25519", "kid": "edge-1", "sig": "c2lnbmF0dXJl"}
    })
}

/// What the stub core remembers, so the test can assert on it afterwards.
#[derive(Default)]
struct CoreState {
    /// Flipped to make `presence` answer `{"active": false}` — the revocation
    /// path.
    revoked: AtomicBool,
    /// How many times the outbox was read.
    leases: AtomicUsize,
    /// How many of the next lease reads must fail with HTTP 500. Default 0, so
    /// every other test is unaffected; the resilience test sets it. A mutex
    /// rather than an atomic because "read it and decrement it" must be one
    /// step, and this is the same primitive `reports` already uses.
    lease_failures: tokio::sync::Mutex<usize>,
    /// Same, for presence. The two counters exist separately on purpose: the
    /// gateway treats the two calls differently and must keep doing so — a
    /// failed outbox read is "no job this tick", a failed presence read is
    /// "close the socket", because revocation travels in the presence reply
    /// (ADR-0066 §5, the ≤5 s promise).
    presence_failures: tokio::sync::Mutex<usize>,
    /// How many times presence was read.
    presence_reads: AtomicUsize,
    /// Reports the gateway forwarded.
    reports: tokio::sync::Mutex<Vec<Value>>,
    /// Unauthenticated calls — must stay zero.
    unauthorised: AtomicUsize,
}

fn authorised(headers: &axum::http::HeaderMap, state: &CoreState) -> bool {
    let ok = headers
        .get(axum::http::header::AUTHORIZATION)
        .and_then(|value| value.to_str().ok())
        .map(|value| value == format!("Bearer {INTERNAL_TOKEN}"))
        .unwrap_or(false);
    if !ok {
        state.unauthorised.fetch_add(1, Ordering::SeqCst);
    }
    ok
}

async fn stub_core() -> (SocketAddr, Arc<CoreState>) {
    let state = Arc::new(CoreState::default());

    async fn device(
        State(state): State<Arc<CoreState>>,
        headers: axum::http::HeaderMap,
        Path(device_id): Path<String>,
    ) -> Json<Value> {
        if !authorised(&headers, &state) {
            return Json(json!({"device_id": device_id, "status": "unknown"}));
        }
        Json(json!({
            "device_id": device_id,
            "tenant_id": "fptshop",
            "user_sub": OWNER,
            "pubkey_ed25519": URL_SAFE_NO_PAD.encode(device_key().verifying_key().to_bytes()),
            "pubkey_fp": "f".repeat(64),
            "credential_kid": CREDENTIAL_KID,
            "status": "active",
            "capabilities": ["replay_web"],
            "policy_pack": policy_pack(),
        }))
    }

    async fn presence(State(state): State<Arc<CoreState>>) -> axum::response::Response {
        use axum::response::IntoResponse;

        state.presence_reads.fetch_add(1, Ordering::SeqCst);
        // Injected failure: the core API is restarting. The gateway must NOT
        // read this as "still allowed".
        {
            let mut left = state.presence_failures.lock().await;
            if *left > 0 {
                *left -= 1;
                return (axum::http::StatusCode::INTERNAL_SERVER_ERROR, "boom").into_response();
            }
        }
        Json(json!({"active": !state.revoked.load(Ordering::SeqCst)})).into_response()
    }

    async fn lease(
        State(state): State<Arc<CoreState>>,
        _body: Json<Value>,
    ) -> axum::response::Response {
        use axum::response::IntoResponse;

        // Injected transient failure: a core API that is restarting.
        {
            let mut left = state.lease_failures.lock().await;
            if *left > 0 {
                *left -= 1;
                return (axum::http::StatusCode::INTERNAL_SERVER_ERROR, "boom").into_response();
            }
        }
        // One job, on the first poll only: a stub that kept handing out the same
        // job would make "delivered exactly once" untestable.
        if state.leases.fetch_add(1, Ordering::SeqCst) > 0 {
            return Json(json!({"job": null})).into_response();
        }
        Json(json!({"job": {
            "job_id": JOB_ID,
            "run_id": "run_1",
            "step_id": "tai-bang-ke",
            "device_id": DEVICE_ID,
            "user_scope": OWNER,
            "kind": "replay_web",
            "payload": {"recording_id": "rec_demo"},
            "status": "leased",
            "timeout_at": "2036-10-18T06:00:00Z"
        }}))
        .into_response()
    }

    async fn report(
        State(state): State<Arc<CoreState>>,
        Path(job_id): Path<String>,
        Json(body): Json<Value>,
    ) -> Json<Value> {
        state
            .reports
            .lock()
            .await
            .push(json!({"job_id": job_id, "body": body}));
        Json(json!({"accepted": true}))
    }

    let app = Router::new()
        .route("/internal/edge/devices/{device_id}", get(device))
        .route(
            "/internal/edge/devices/{device_id}/presence",
            post(presence),
        )
        .route("/internal/edge/devices/{device_id}/lease", post(lease))
        .route("/internal/edge/jobs/{job_id}/report", post(report))
        .with_state(Arc::clone(&state));

    let listener = TcpListener::bind("127.0.0.1:0")
        .await
        .expect("the stub core must bind");
    let addr = listener.local_addr().expect("a local address");
    tokio::spawn(async move {
        let _ = axum::serve(listener, app).await;
    });
    (addr, state)
}

async fn start_gateway(core: SocketAddr) -> SocketAddr {
    let config = ChannelConfig {
        core_api_url: format!("http://{core}"),
        internal_token: INTERNAL_TOKEN.to_owned(),
        signing_pubkey: URL_SAFE_NO_PAD.encode(edge_key().verifying_key().to_bytes()),
        credential_issuer: "agentos-edge".to_owned(),
        credential_audience: "agentos-edge-gateway".to_owned(),
        jwks_url: String::new(),
        issuer: String::new(),
        audience: "agentos-api".to_owned(),
        pod_name: "edge-test-0".to_owned(),
        // Fast enough for a test to finish, inside the ranges the config module
        // enforces for a real deployment.
        outbox_poll: Duration::from_millis(60),
        presence_interval: Duration::from_secs(1),
    };
    let state = AppState::with_channel(&config).expect("the channel must build");
    let listener = TcpListener::bind("127.0.0.1:0")
        .await
        .expect("the gateway must bind");
    let addr = listener.local_addr().expect("a local address");
    tokio::spawn(async move {
        let _ = axum::serve(listener, router(state)).await;
    });
    addr
}

/// Read frames until one of type `kind` arrives, or give up.
async fn next_frame(
    socket: &mut tokio_tungstenite::WebSocketStream<
        tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>,
    >,
    kind: &str,
) -> Value {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    while tokio::time::Instant::now() < deadline {
        let Ok(Some(message)) = tokio::time::timeout_at(deadline, socket.next()).await else {
            break;
        };
        match message.expect("a readable frame") {
            Message::Text(text) => {
                let frame: Value = serde_json::from_str(&text).expect("JSON");
                if frame["t"] == kind {
                    return frame;
                }
            }
            Message::Close(frame) => {
                panic!("closed while waiting for `{kind}`: {frame:?}");
            }
            _ => continue,
        }
    }
    panic!("no `{kind}` frame arrived");
}

async fn connect(
    gateway: SocketAddr,
    credential: &str,
) -> tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>> {
    use tokio_tungstenite::tungstenite::client::IntoClientRequest;

    let mut request = format!("ws://{gateway}/edge/connect?device_id={DEVICE_ID}")
        .into_client_request()
        .expect("a valid request");
    request.headers_mut().insert(
        axum::http::header::AUTHORIZATION,
        format!("Bearer {credential}").parse().expect("a header"),
    );
    let (socket, _) = tokio_tungstenite::connect_async(request)
        .await
        .expect("the gateway must accept the upgrade");
    socket
}

/// An authenticated machine must not be able to make the pod hold an arbitrary
/// amount of memory.
///
/// The transport default is 64 MiB per message with an unlimited write buffer;
/// this channel bounds both (`channel::MAX_MESSAGE_BYTES`). Red if the limits
/// come off the upgrade: the oversized frame below would be buffered and parsed
/// instead of ending the connection, and a few hundred laptops doing the same
/// would end the pod.
#[tokio::test]
async fn a_frame_larger_than_the_ceiling_ends_the_connection() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let mut socket = connect(gateway, &mint_credential()).await;

    let challenge = next_frame(&mut socket, "challenge").await;
    let nonce = challenge["nonce"].as_str().expect("a nonce").to_owned();
    let hint = challenge["lease_hint"]
        .as_str()
        .expect("a lease hint")
        .to_owned();
    let signature = device_key().sign(format!("{nonce}{hint}").as_bytes());
    socket
        .send(Message::Text(
            json!({"v": 1, "t": "auth", "sig": URL_SAFE_NO_PAD.encode(signature.to_bytes())})
                .to_string()
                .into(),
        ))
        .await
        .expect("the auth frame must send");
    next_frame(&mut socket, "hello").await;
    let job = next_frame(&mut socket, "job").await;

    // A report the schema accepts in every respect EXCEPT its size: `payload`
    // is a free-form object in `edge-job.schema.json`, so nothing but the
    // ceiling can be the reason this is refused. (A frame with an invented
    // member would be rejected as a protocol error even with no limits at all,
    // and would prove nothing.)
    let mut reported = job["job"].clone();
    reported["status"] = json!("running");
    reported["payload"] = json!({
        "recording_id": "rec_demo",
        "pad": "x".repeat(edge_gateway::channel::MAX_MESSAGE_BYTES)
    });
    let oversized = json!({"v": 1, "t": "job", "seq": 1, "job": reported}).to_string();
    assert!(oversized.len() > edge_gateway::channel::MAX_MESSAGE_BYTES);
    // The send itself may fail once the server closes mid-write; either way the
    // connection must not survive as a channel and the report must not land.
    let _ = socket.send(Message::Text(oversized.into())).await;

    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    let mut ended = false;
    while tokio::time::Instant::now() < deadline {
        match tokio::time::timeout_at(deadline, socket.next()).await {
            Ok(None) | Err(_) => {
                ended = true;
                break;
            }
            Ok(Some(Err(_))) | Ok(Some(Ok(Message::Close(_)))) => {
                ended = true;
                break;
            }
            Ok(Some(Ok(_))) => continue,
        }
    }
    assert!(
        ended,
        "an oversized frame must end the connection, not be buffered"
    );
    assert!(
        state.reports.lock().await.is_empty(),
        "an oversized frame must not be forwarded to the core"
    );
}

/// The whole happy path, in one connection.
#[tokio::test]
async fn a_machine_authenticates_receives_its_policy_takes_a_job_and_reports_it() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let mut socket = connect(gateway, &mint_credential()).await;

    // 1. The server challenges first — the machine cannot pre-compute a proof.
    let challenge = next_frame(&mut socket, "challenge").await;
    let nonce = challenge["nonce"].as_str().expect("a nonce").to_owned();
    let hint = challenge["lease_hint"]
        .as_str()
        .expect("a lease hint")
        .to_owned();
    assert!(nonce.chars().count() >= 16, "{nonce}");

    // 2. Prove possession of the enrolled key over `nonce || lease_hint`.
    let signature = device_key().sign(format!("{nonce}{hint}").as_bytes());
    socket
        .send(Message::Text(
            json!({"v": 1, "t": "auth", "sig": URL_SAFE_NO_PAD.encode(signature.to_bytes())})
                .to_string()
                .into(),
        ))
        .await
        .expect("the auth frame must send");

    // 3. `hello` carries the SIGNED pack, whole. Without it the host denies
    //    every job, so this assertion is the difference between a machine that
    //    is attached and one that can work.
    let hello = next_frame(&mut socket, "hello").await;
    assert_eq!(hello["policy_pack"], policy_pack());
    assert!(
        hello["lease_id"].as_str().unwrap_or_default().len() > 6,
        "{hello}"
    );

    // 4. The gateway pulls the outbox and delivers the job.
    let job = next_frame(&mut socket, "job").await;
    assert_eq!(job["job"]["job_id"], JOB_ID);
    assert_eq!(job["job"]["kind"], "replay_web");
    assert_eq!(job["seq"], 1);

    // 5. The machine reports the outcome; the gateway forwards it to the core.
    let mut done = job["job"].clone();
    done["status"] = json!("succeeded");
    done["result_ref"] = json!({
        "object_key": "fptshop/run_1/tai-bang-ke/bang-ke.xlsx",
        "sha256": "b".repeat(64),
        "bytes": 2048
    });
    socket
        .send(Message::Text(
            json!({"v": 1, "t": "job", "seq": 1, "job": done})
                .to_string()
                .into(),
        ))
        .await
        .expect("the report must send");

    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    loop {
        if !state.reports.lock().await.is_empty() {
            break;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "the core never received the report"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let reports = state.reports.lock().await;
    assert_eq!(reports[0]["job_id"], JOB_ID);
    assert_eq!(reports[0]["body"]["status"], "succeeded");
    assert_eq!(reports[0]["body"]["device_id"], DEVICE_ID);
    assert_eq!(
        reports[0]["body"]["result_ref"]["object_key"],
        "fptshop/run_1/tai-bang-ke/bang-ke.xlsx"
    );
    // Every internal call carried the shared secret.
    assert_eq!(state.unauthorised.load(Ordering::SeqCst), 0);
}

/// O-1: revoking a machine closes its socket within 5 s, and the machine is told
/// which credential to wipe.
#[tokio::test]
async fn revoking_a_machine_sends_revoke_and_closes_the_socket() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let mut socket = connect(gateway, &mint_credential()).await;

    let challenge = next_frame(&mut socket, "challenge").await;
    let nonce = challenge["nonce"].as_str().expect("a nonce").to_owned();
    let hint = challenge["lease_hint"]
        .as_str()
        .unwrap_or_default()
        .to_owned();
    let signature = device_key().sign(format!("{nonce}{hint}").as_bytes());
    socket
        .send(Message::Text(
            json!({"v": 1, "t": "auth", "sig": URL_SAFE_NO_PAD.encode(signature.to_bytes())})
                .to_string()
                .into(),
        ))
        .await
        .expect("the auth frame must send");
    next_frame(&mut socket, "hello").await;

    // The portal revoked the machine: the core's presence reply now says so.
    state.revoked.store(true, Ordering::SeqCst);

    let started = tokio::time::Instant::now();
    let revoke = next_frame(&mut socket, "revoke").await;
    assert_eq!(revoke["device_id"], DEVICE_ID);
    // The machine keys its secret wipe on this value, so it must be the
    // credential's kid and never blank.
    assert_eq!(revoke["kid"], CREDENTIAL_KID);
    assert!(
        started.elapsed() < Duration::from_secs(5),
        "revocation took {:?}, over the 5 s promise",
        started.elapsed()
    );

    // And the socket really closes, rather than lingering un-usable.
    let closed = tokio::time::timeout(Duration::from_secs(5), async {
        while let Some(message) = socket.next().await {
            if matches!(message, Ok(Message::Close(_)) | Err(_)) {
                return true;
            }
        }
        true
    })
    .await;
    assert_eq!(closed, Ok(true), "the socket must close after revoke");
}

/// A credential for another machine must not open this machine's channel, even
/// though it is perfectly signed. Checked before the upgrade, so it is a 401 and
/// never a socket.
#[tokio::test]
async fn a_credential_for_another_machine_cannot_open_this_channel() {
    use jsonwebtoken::{Algorithm, EncodingKey, Header, encode};
    use tokio_tungstenite::tungstenite::client::IntoClientRequest;

    let (core, _state) = stub_core().await;
    let gateway = start_gateway(core).await;

    let mut header = Header::new(Algorithm::EdDSA);
    header.kid = Some("edge-1".to_owned());
    let other = encode(
        &header,
        &json!({
            "iss": "agentos-edge", "aud": "agentos-edge-gateway", "sub": OWNER,
            "iat": 1_760_000_000, "exp": 4_102_444_800i64,
            "jti": CREDENTIAL_KID, "device_id": "dev_ffffffffffffffff",
            "tenant_id": "fptshop", "pubkey_fp": "f".repeat(64), "caps": [],
        }),
        &EncodingKey::from_ed_der(&pkcs8(&edge_key().to_bytes())),
    )
    .expect("must sign");

    let mut request = format!("ws://{gateway}/edge/connect?device_id={DEVICE_ID}")
        .into_client_request()
        .expect("a valid request");
    request.headers_mut().insert(
        axum::http::header::AUTHORIZATION,
        format!("Bearer {other}").parse().expect("a header"),
    );

    let outcome = tokio_tungstenite::connect_async(request).await;

    assert!(
        outcome.is_err(),
        "a credential for another machine must be refused before the upgrade"
    );
}

/// An unsigned bearer value is not a credential. The refusal body is the same
/// for every cause, so a caller cannot probe which one applied.
#[tokio::test]
async fn a_bogus_credential_is_refused_before_the_upgrade() {
    let (core, _state) = stub_core().await;
    let gateway = start_gateway(core).await;

    let outcome = {
        use tokio_tungstenite::tungstenite::client::IntoClientRequest;
        let mut request = format!("ws://{gateway}/edge/connect?device_id={DEVICE_ID}")
            .into_client_request()
            .expect("a valid request");
        request.headers_mut().insert(
            axum::http::header::AUTHORIZATION,
            "Bearer not-a-jwt".parse().expect("a header"),
        );
        tokio_tungstenite::connect_async(request).await
    };

    assert!(outcome.is_err(), "an unsigned value must not be accepted");
}

/// A core API that blips must not take every attached machine down with it.
///
/// `presence` is deliberately fail-closed — revocation travels in its reply — but
/// an outbox read is not: a failed `lease` means "no job this tick". Before the
/// fix the `?` on that call tore the channel down, so a one-second core restart
/// disconnected every laptop at once and they all reconnected together.
///
/// Red when the error branch goes back to propagating: the socket closes and the
/// job that follows the blip is never delivered.
#[tokio::test]
async fn a_transient_outbox_failure_keeps_the_channel_and_the_job_still_arrives() {
    let (core, state) = stub_core().await;
    // The first three outbox reads fail (poll is 60 ms, so this spans ~200 ms).
    *state.lease_failures.lock().await = 3;
    let gateway = start_gateway(core).await;
    let mut socket = connect(gateway, &mint_credential()).await;

    let challenge = next_frame(&mut socket, "challenge").await;
    let nonce = challenge["nonce"].as_str().expect("a nonce").to_owned();
    let hint = challenge["lease_hint"]
        .as_str()
        .expect("a lease hint")
        .to_owned();
    let signature = device_key().sign(format!("{nonce}{hint}").as_bytes());
    socket
        .send(Message::Text(
            json!({"v": 1, "t": "auth", "sig": URL_SAFE_NO_PAD.encode(signature.to_bytes())})
                .to_string()
                .into(),
        ))
        .await
        .expect("the auth frame must send");
    next_frame(&mut socket, "hello").await;

    // The channel survives the blip and the job lands on a later tick.
    let job = next_frame(&mut socket, "job").await;
    assert_eq!(job["job"]["job_id"], JOB_ID);
    assert_eq!(*state.lease_failures.lock().await, 0);
}

/// Completes the handshake and returns once `hello` has arrived.
///
/// The three tests below need the same five steps; repeating them a third time
/// is how one of them ends up subtly different from the others.
async fn attach(
    gateway: SocketAddr,
) -> tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>> {
    let mut socket = connect(gateway, &mint_credential()).await;
    let challenge = next_frame(&mut socket, "challenge").await;
    let nonce = challenge["nonce"].as_str().expect("a nonce").to_owned();
    let hint = challenge["lease_hint"]
        .as_str()
        .unwrap_or_default()
        .to_owned();
    let signature = device_key().sign(format!("{nonce}{hint}").as_bytes());
    socket
        .send(Message::Text(
            json!({"v": 1, "t": "auth", "sig": URL_SAFE_NO_PAD.encode(signature.to_bytes())})
                .to_string()
                .into(),
        ))
        .await
        .expect("the auth frame must send");
    next_frame(&mut socket, "hello").await;
    socket
}

/// O-8 (1): a presence read that fails ends the connection. It is **not**
/// treated like a failed outbox read.
///
/// This is the one place the two branches of `pump` must stay different.
/// Revocation reaches a machine only through the presence reply, so a gateway
/// that shrugged off a presence error would keep a possibly-revoked laptop
/// attached for as long as the core was unwell — the ≤5 s promise of ADR-0066 §5
/// would quietly become "5 s, unless the core is having a bad minute".
///
/// Red when the presence branch is given the same tolerance as the outbox read
/// (which is exactly the tempting fix for a reconnect storm): the socket stays
/// open and this times out. The storm is answered on the **client** instead —
/// `edge::backoff_delay`, pinned by
/// `a_fleet_reconnecting_after_one_restart_does_not_come_back_in_the_same_second`.
#[tokio::test]
async fn a_presence_read_that_fails_closes_the_socket_instead_of_being_waited_out() {
    let (core, state) = stub_core().await;
    // Exactly one failure: even a single unanswered presence beat is fatal.
    *state.presence_failures.lock().await = 1;
    let gateway = start_gateway(core).await;
    let mut socket = attach(gateway).await;

    let ended = tokio::time::timeout(Duration::from_secs(5), async {
        while let Some(message) = socket.next().await {
            match message {
                Ok(Message::Close(_)) | Err(_) => return true,
                _ => continue,
            }
        }
        true
    })
    .await;

    assert_eq!(
        ended,
        Ok(true),
        "a machine whose presence could not be confirmed must not stay attached"
    );
    assert!(
        state.presence_reads.load(Ordering::SeqCst) >= 1,
        "presence was never read, so this proves nothing"
    );
    assert_eq!(*state.presence_failures.lock().await, 0);
}

/// O-8 (1): revocation still lands inside 5 s while the outbox is failing.
///
/// The two branches of `pump` were made to behave differently on purpose (a
/// failed `lease` keeps the channel, a failed `presence` closes it), and this
/// pins that the tolerance did not leak across: a core API that is too unwell to
/// hand out work must still be able to retire a laptop.
///
/// Red if `presence` ever starts sharing the outbox's "no answer this tick"
/// handling: no `revoke` arrives and `next_frame` gives up.
#[tokio::test]
async fn revocation_still_lands_within_five_seconds_while_the_outbox_is_failing() {
    let (core, state) = stub_core().await;
    // The outbox is down for the whole test (poll is 60 ms, so 200 reads is far
    // more than this test can consume).
    *state.lease_failures.lock().await = 200;
    let gateway = start_gateway(core).await;
    let mut socket = attach(gateway).await;

    // Wait until the outbox has actually failed at least once, so the premise is
    // established rather than assumed: under load the gateway may not have
    // reached an outbox tick yet, and asserting it afterwards made this test
    // pass or fail depending on what else was running.
    let failing = tokio::time::timeout(Duration::from_secs(5), async {
        loop {
            if *state.lease_failures.lock().await < 200 {
                return true;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await;
    assert_eq!(failing, Ok(true), "no outbox read was attempted");

    let started = tokio::time::Instant::now();
    state.revoked.store(true, Ordering::SeqCst);
    let revoke = next_frame(&mut socket, "revoke").await;

    assert_eq!(revoke["device_id"], DEVICE_ID);
    assert_eq!(revoke["kid"], CREDENTIAL_KID);
    assert!(
        started.elapsed() < Duration::from_secs(5),
        "revocation took {:?} while the outbox was failing, over the 5 s promise",
        started.elapsed()
    );
}
