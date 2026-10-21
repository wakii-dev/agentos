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
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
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
    policy_pack_v(3)
}

fn policy_pack_v(version: u64) -> Value {
    json!({
        "policy_version": version,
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
    /// The per-machine server→machine counter (`edge_devices.seq_out`). Starts
    /// far from 0 in `stub_core` so a gateway numbering frames itself (1, 2, …)
    /// cannot pass by coincidence.
    seq_out: AtomicU64,
    /// Calls to `POST …/seq` (non-job frames only).
    seq_calls: AtomicUsize,
    /// When set, `…/seq` answers `{"seq": null}` — the core's reply for a
    /// machine that is no longer active (TD-0603).
    seq_refused: AtomicBool,
    /// Pack version in force; `device` and `presence` both report it.
    policy_version: AtomicU64,
    /// `status` the device row reports. `None` ⇒ "active".
    status: tokio::sync::Mutex<Option<String>>,
    /// What `resume` hands back, and the bodies it was called with.
    resume_jobs: tokio::sync::Mutex<Vec<Value>>,
    resume_from: AtomicU64,
    resumes: tokio::sync::Mutex<Vec<Value>>,
    /// `seq`s the gateway forwarded to `…/ack`.
    acks: tokio::sync::Mutex<Vec<u64>>,
    /// How many of the next report calls must fail with HTTP 500.
    report_failures: tokio::sync::Mutex<usize>,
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
    let state = Arc::new(CoreState {
        seq_out: AtomicU64::new(41),
        policy_version: AtomicU64::new(3),
        ..CoreState::default()
    });

    async fn device(
        State(state): State<Arc<CoreState>>,
        headers: axum::http::HeaderMap,
        Path(device_id): Path<String>,
    ) -> Json<Value> {
        if !authorised(&headers, &state) {
            return Json(json!({"device_id": device_id, "status": "unknown"}));
        }
        let status = state
            .status
            .lock()
            .await
            .clone()
            .unwrap_or_else(|| "active".to_owned());
        if status == "unknown" {
            return Json(json!({"device_id": device_id, "status": "unknown"}));
        }
        Json(json!({
            "device_id": device_id,
            "tenant_id": "fptshop",
            "user_sub": OWNER,
            "pubkey_ed25519": URL_SAFE_NO_PAD.encode(device_key().verifying_key().to_bytes()),
            "pubkey_fp": "f".repeat(64),
            "credential_kid": CREDENTIAL_KID,
            "status": status,
            "capabilities": ["replay_web"],
            "policy_pack": policy_pack_v(state.policy_version.load(Ordering::SeqCst)),
            "seq_out": state.seq_out.load(Ordering::SeqCst),
            "seq_in": 0,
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
        Json(json!({
            "active": !state.revoked.load(Ordering::SeqCst),
            "policy_version": state.policy_version.load(Ordering::SeqCst),
        }))
        .into_response()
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
            return Json(json!({"job": null, "seq": null})).into_response();
        }
        let seq = state.seq_out.fetch_add(1, Ordering::SeqCst) + 1;
        Json(json!({"seq": seq, "job": {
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
    ) -> axum::response::Response {
        use axum::response::IntoResponse;

        {
            let mut left = state.report_failures.lock().await;
            if *left > 0 {
                *left -= 1;
                return (axum::http::StatusCode::INTERNAL_SERVER_ERROR, "boom").into_response();
            }
        }
        state
            .reports
            .lock()
            .await
            .push(json!({"job_id": job_id, "body": body}));
        Json(json!({"accepted": true})).into_response()
    }

    async fn resume(State(state): State<Arc<CoreState>>, Json(body): Json<Value>) -> Json<Value> {
        state.resumes.lock().await.push(body);
        let jobs = state.resume_jobs.lock().await.clone();
        Json(json!({"jobs": jobs, "resume_from": state.resume_from.load(Ordering::SeqCst)}))
    }

    async fn ack(State(state): State<Arc<CoreState>>, Json(body): Json<Value>) -> Json<Value> {
        state
            .acks
            .lock()
            .await
            .push(body["seq"].as_u64().expect("ack carries a seq"));
        Json(json!({"ok": true}))
    }

    async fn next_seq(State(state): State<Arc<CoreState>>) -> Json<Value> {
        state.seq_calls.fetch_add(1, Ordering::SeqCst);
        if state.seq_refused.load(Ordering::SeqCst) {
            return Json(json!({"seq": null, "error": "inactive"}));
        }
        Json(json!({"seq": state.seq_out.fetch_add(1, Ordering::SeqCst) + 1}))
    }

    let app = Router::new()
        .route("/internal/edge/devices/{device_id}", get(device))
        .route(
            "/internal/edge/devices/{device_id}/presence",
            post(presence),
        )
        .route("/internal/edge/devices/{device_id}/lease", post(lease))
        .route("/internal/edge/devices/{device_id}/resume", post(resume))
        .route("/internal/edge/devices/{device_id}/ack", post(ack))
        .route("/internal/edge/devices/{device_id}/seq", post(next_seq))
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
    // The seq is the one the CORE issued (seq_out 41 → 42), not a connection
    // counter starting at 1 (D-6). Red if the local counter comes back.
    assert_eq!(job["seq"], 42);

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
    // 6. The core ruled on it, so the host is told it may drop its journal (M4).
    let ack = next_frame(&mut socket, "ack").await;
    assert_eq!(ack["seq"], 1, "the ack names the HOST's frame seq: {ack}");
    assert_eq!(ack["job_id"], JOB_ID);

    let reports = state.reports.lock().await;
    assert_eq!(reports[0]["job_id"], JOB_ID);
    assert_eq!(reports[0]["body"]["seq"], 1);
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

type Socket =
    tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>>;

/// The handshake, with extra members on the `auth` frame (the host's sequence
/// marks). Returns the socket and the `hello`.
async fn attach_with(gateway: SocketAddr, auth_extra: Value) -> (Socket, Value) {
    let mut socket = connect(gateway, &mint_credential()).await;
    let challenge = next_frame(&mut socket, "challenge").await;
    let nonce = challenge["nonce"].as_str().expect("a nonce").to_owned();
    let hint = challenge["lease_hint"]
        .as_str()
        .unwrap_or_default()
        .to_owned();
    let signature = device_key().sign(format!("{nonce}{hint}").as_bytes());
    let mut auth =
        json!({"v": 1, "t": "auth", "sig": URL_SAFE_NO_PAD.encode(signature.to_bytes())});
    if let (Some(auth), Some(extra)) = (auth.as_object_mut(), auth_extra.as_object()) {
        auth.extend(extra.clone());
    }
    socket
        .send(Message::Text(auth.to_string().into()))
        .await
        .expect("the auth frame must send");
    let hello = next_frame(&mut socket, "hello").await;
    (socket, hello)
}

async fn send_json(socket: &mut Socket, frame: Value) {
    socket
        .send(Message::Text(frame.to_string().into()))
        .await
        .expect("the frame must send");
}

/// Poll `check` until it holds or 5 s pass.
async fn eventually<F, Fut>(what: &str, mut check: F)
where
    F: FnMut() -> Fut,
    Fut: std::future::Future<Output = bool>,
{
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    while !check().await {
        assert!(tokio::time::Instant::now() < deadline, "{what}");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

const RESUMED_JOB_ID: &str = "ej_fedcba9876543210";

/// D-6 / A2 / A6: on re-attach the gateway hands the host's sequence marks to
/// the core, takes `resume_from` from it, and re-sends the jobs still leased to
/// this machine under their ORIGINAL `seq`.
///
/// Red when the auth frame's marks are dropped again (the resume body has
/// nulls), when `resume_from` goes back to a constant 0, or when the leased job
/// is not re-sent / is re-numbered.
#[tokio::test]
async fn re_attaching_resumes_from_the_core_and_re_sends_leased_jobs_with_their_original_seq() {
    let (core, state) = stub_core().await;
    state.resume_jobs.lock().await.push(json!({
        "seq": 17,
        "job": {
            "job_id": RESUMED_JOB_ID,
            "run_id": "run_1",
            "step_id": "doc-file",
            "kind": "file_read",
            "payload": {"path": "~/Documents/a.xlsx", "level": 1},
            "status": "leased",
            "timeout_at": "2036-10-18T06:00:00Z"
        }
    }));
    state.resume_from.store(9, Ordering::SeqCst);
    let gateway = start_gateway(core).await;

    let (mut socket, hello) =
        attach_with(gateway, json!({"last_seq_in": 16, "last_seq_out": 9})).await;

    assert_eq!(hello["resume_from"], 9, "{hello}");
    let resumes = state.resumes.lock().await.clone();
    assert_eq!(resumes.len(), 1);
    assert_eq!(resumes[0]["last_seq_in"], 16);
    assert_eq!(resumes[0]["last_seq_out"], 9);
    assert_eq!(resumes[0]["lease_pod"], "edge-test-0");
    assert_eq!(resumes[0]["lease_id"], hello["lease_id"]);

    // The first job after hello is the re-delivered one, under seq 17.
    let job = next_frame(&mut socket, "job").await;
    assert_eq!(job["job"]["job_id"], RESUMED_JOB_ID);
    assert_eq!(job["seq"], 17);
    // New work then follows under the core's next number.
    let fresh = next_frame(&mut socket, "job").await;
    assert_eq!(fresh["job"]["job_id"], JOB_ID);
    assert_eq!(fresh["seq"], 42);
}

/// M4 (host → core): an `ack{seq}` from the host reaches `…/ack`, so the job it
/// names stops being re-delivered on resume. Red if `Ack` is swallowed again.
#[tokio::test]
async fn a_host_ack_is_forwarded_to_the_core() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;
    let job = next_frame(&mut socket, "job").await;

    send_json(
        &mut socket,
        json!({"v": 1, "t": "ack", "seq": job["seq"], "job_id": JOB_ID}),
    )
    .await;

    eventually("the core never received the ack", || async {
        state.acks.lock().await.as_slice() == [42]
    })
    .await;
}

/// M8: a core that fails on a report must not cost the machine its channel,
/// and the failed report must NOT be acked (the host keeps it journalled).
///
/// Red if the report error propagates again (the socket closes and the second
/// report never lands), or if the gateway acks a report the core never took.
#[tokio::test]
async fn a_report_the_core_fails_on_keeps_the_socket_and_is_not_acked() {
    let (core, state) = stub_core().await;
    *state.report_failures.lock().await = 1;
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;
    let job = next_frame(&mut socket, "job").await;

    let mut running = job["job"].clone();
    running["status"] = json!("running");
    send_json(
        &mut socket,
        json!({"v": 1, "t": "job", "seq": 1, "job": running}),
    )
    .await;
    let mut done = job["job"].clone();
    done["status"] = json!("succeeded");
    send_json(
        &mut socket,
        json!({"v": 1, "t": "job", "seq": 2, "job": done}),
    )
    .await;

    // The first ack the host sees is for frame 2: frame 1 was never acked, and
    // the socket survived to carry the second report.
    let ack = next_frame(&mut socket, "ack").await;
    assert_eq!(ack["seq"], 2, "{ack}");
    let reports = state.reports.lock().await;
    assert_eq!(reports.len(), 1);
    assert_eq!(reports[0]["body"]["status"], "succeeded");
}

/// A3/B-1/B-5: a new pack version reaches an attached machine as a
/// `policy_pack` frame numbered by the core — and an unchanged version pushes
/// nothing.
///
/// Red if the presence branch stops comparing versions (no frame arrives), or
/// if it pushes on every beat (`seq_calls` is non-zero before the bump).
#[tokio::test]
async fn a_new_policy_version_is_pushed_and_an_unchanged_one_is_not() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let (mut socket, hello) = attach_with(gateway, json!({})).await;
    assert_eq!(hello["policy_pack"]["policy_version"], 3);

    // Over one presence interval (1 s in tests) with the version unchanged.
    tokio::time::sleep(Duration::from_millis(1300)).await;
    assert_eq!(
        state.seq_calls.load(Ordering::SeqCst),
        0,
        "nothing must be pushed while the version is unchanged"
    );

    state.policy_version.store(4, Ordering::SeqCst);
    let push = next_frame(&mut socket, "policy_pack").await;
    assert_eq!(push["policy_pack"], policy_pack_v(4));
    assert_eq!(state.seq_calls.load(Ordering::SeqCst), 1);
    assert!(
        push["seq"].as_u64().expect("a seq") > 41,
        "the push must carry a core-issued seq: {push}"
    );
}

/// TD-0603: a core that answers `{"seq": null}` gets no frame pushed, is asked
/// once (not on every beat), and the channel stays up.
///
/// Red if `seq: null` is parsed as an error again: the push is retried on every
/// presence beat (`seq_calls` > 1), or the socket is torn down.
#[tokio::test]
async fn a_refused_seq_skips_the_policy_push_once_and_keeps_the_channel() {
    let (core, state) = stub_core().await;
    let gateway = start_gateway(core).await;
    let (mut socket, _) = attach_with(gateway, json!({})).await;
    let job = next_frame(&mut socket, "job").await;

    state.seq_refused.store(true, Ordering::SeqCst);
    state.policy_version.store(4, Ordering::SeqCst);

    // Three presence beats (1 s each in tests): no policy_pack may arrive.
    let deadline = tokio::time::Instant::now() + Duration::from_millis(3200);
    while let Ok(Some(message)) = tokio::time::timeout_at(deadline, socket.next()).await {
        if let Message::Text(text) = message.expect("a readable frame") {
            let frame: Value = serde_json::from_str(&text).expect("JSON");
            assert_ne!(frame["t"], "policy_pack", "an un-numbered push: {frame}");
        }
    }
    assert_eq!(
        state.seq_calls.load(Ordering::SeqCst),
        1,
        "a refused seq must be asked for once, not on every beat"
    );

    // Still attached: an ack still reaches the core.
    send_json(
        &mut socket,
        json!({"v": 1, "t": "ack", "seq": job["seq"], "job_id": JOB_ID}),
    )
    .await;
    eventually("the channel closed after a refused seq", || async {
        state.acks.lock().await.as_slice() == [42]
    })
    .await;
}

/// A5: a machine the core says is revoked (or does not know) is refused BEFORE
/// the upgrade with 403 and a reason the host can act on — not the 401 that
/// means "refresh your token".
#[tokio::test]
async fn a_revoked_or_unknown_machine_is_refused_with_403_and_its_reason() {
    use tokio_tungstenite::tungstenite::Error as WsError;
    use tokio_tungstenite::tungstenite::client::IntoClientRequest;

    for (status, reason) in [("revoked", "revoked"), ("unknown", "unknown")] {
        let (core, state) = stub_core().await;
        *state.status.lock().await = Some(status.to_owned());
        let gateway = start_gateway(core).await;

        let mut request = format!("ws://{gateway}/edge/connect?device_id={DEVICE_ID}")
            .into_client_request()
            .expect("a valid request");
        request.headers_mut().insert(
            axum::http::header::AUTHORIZATION,
            format!("Bearer {}", mint_credential())
                .parse()
                .expect("a header"),
        );
        let outcome = tokio_tungstenite::connect_async(request).await;

        let Err(WsError::Http(response)) = outcome else {
            panic!("a {status} machine must be refused with an HTTP status");
        };
        assert_eq!(response.status(), 403, "{status}");
        assert_eq!(
            response
                .headers()
                .get("x-edge-refusal")
                .and_then(|value| value.to_str().ok()),
            Some(reason),
            "{status}"
        );
    }
}
