//! The shared harness for the `/edge/connect` integration tests: a stub core
//! API that answers with the bodies `services/api/_devices_internal.py`
//! documents, the gateway under test, and a WebSocket client playing the Cowork
//! host. One copy, so the channel tests (`edge_connect.rs`) and the approval
//! tests (`edge_approvals.rs`) cannot drift into two different stubs.
//!
//! Each test binary uses a different subset, hence `dead_code` is allowed.
#![allow(dead_code)]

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

pub const DEVICE_ID: &str = "dev_0123456789abcdef";
pub const JOB_ID: &str = "ej_0123456789abcdef";
pub const CREDENTIAL_KID: &str = "dck_0123456789abcdef";
pub const OWNER: &str = "finance.lead";
pub const INTERNAL_TOKEN: &str = "tok_internal_test";

/// The machine's key: the private half never leaves a real workstation, so this
/// fixture is the only place one exists.
pub fn device_key() -> SigningKey {
    SigningKey::from_bytes(&[7u8; 32])
}

/// The Edge signing key. The gateway gets only `verifying_key`.
pub fn edge_key() -> SigningKey {
    SigningKey::from_bytes(&[3u8; 32])
}

/// RFC 8410 PKCS#8 wrapper around a raw Ed25519 seed — what
/// `EncodingKey::from_ed_der` expects.
pub fn pkcs8(seed: &[u8; 32]) -> Vec<u8> {
    let mut der = vec![
        0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x04, 0x22, 0x04,
        0x20,
    ];
    der.extend_from_slice(seed);
    der
}

/// Mint a device credential exactly as `devices/credentials.py` does.
pub fn mint_credential() -> String {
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

pub fn policy_pack() -> Value {
    policy_pack_v(3)
}

pub fn policy_pack_v(version: u64) -> Value {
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
pub struct CoreState {
    /// Flipped to make `presence` answer `{"active": false}` — the revocation
    /// path.
    pub revoked: AtomicBool,
    /// How many times the outbox was read.
    pub leases: AtomicUsize,
    /// How many of the next lease reads must fail with HTTP 500. Default 0, so
    /// every other test is unaffected; the resilience test sets it. A mutex
    /// rather than an atomic because "read it and decrement it" must be one
    /// step, and this is the same primitive `reports` already uses.
    pub lease_failures: tokio::sync::Mutex<usize>,
    /// Same, for presence. The two counters exist separately on purpose: the
    /// gateway treats the two calls differently and must keep doing so — a
    /// failed outbox read is "no job this tick", a failed presence read is
    /// "close the socket", because revocation travels in the presence reply
    /// (ADR-0066 §5, the ≤5 s promise).
    pub presence_failures: tokio::sync::Mutex<usize>,
    /// How many times presence was read.
    pub presence_reads: AtomicUsize,
    /// Reports the gateway forwarded.
    pub reports: tokio::sync::Mutex<Vec<Value>>,
    /// Unauthenticated calls — must stay zero.
    pub unauthorised: AtomicUsize,
    /// The per-machine server→machine counter (`edge_devices.seq_out`). Starts
    /// far from 0 in `stub_core` so a gateway numbering frames itself (1, 2, …)
    /// cannot pass by coincidence.
    pub seq_out: AtomicU64,
    /// Calls to `POST …/seq` (non-job frames only).
    pub seq_calls: AtomicUsize,
    /// When set, `…/seq` answers `{"seq": null}` — the core's reply for a
    /// machine that is no longer active (TD-0603).
    pub seq_refused: AtomicBool,
    /// Pack version in force; `device` and `presence` both report it.
    pub policy_version: AtomicU64,
    /// `status` the device row reports. `None` ⇒ "active".
    pub status: tokio::sync::Mutex<Option<String>>,
    /// What `resume` hands back, and the bodies it was called with.
    pub resume_jobs: tokio::sync::Mutex<Vec<Value>>,
    pub resume_from: AtomicU64,
    pub resumes: tokio::sync::Mutex<Vec<Value>>,
    /// `seq`s the gateway forwarded to `…/ack`.
    pub acks: tokio::sync::Mutex<Vec<u64>>,
    /// How many of the next report calls must fail with HTTP 500.
    pub report_failures: tokio::sync::Mutex<usize>,
    /// Bodies the gateway sent to `…/approvals` (spec mcp-enablement R-13).
    pub approval_requests: tokio::sync::Mutex<Vec<Value>>,
    /// What `…/approvals` answers: `Some(body)` ⇒ 200 with that body, `None`
    /// (the default) ⇒ HTTP 500 — a core that cannot be asked.
    pub approval_reply: tokio::sync::Mutex<Option<Value>>,
    /// Decided results `…/approval-results` hands out, one per call, each
    /// numbered from `seq_out` the way the core numbers a lease.
    pub approval_results: tokio::sync::Mutex<std::collections::VecDeque<Value>>,
    /// Lease bodies `…/approval-results` was called with.
    pub approval_result_reads: tokio::sync::Mutex<Vec<Value>>,
    /// How many of the next `…/approval-results` reads must fail with 500.
    pub approval_result_failures: tokio::sync::Mutex<usize>,
}

pub fn authorised(headers: &axum::http::HeaderMap, state: &CoreState) -> bool {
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

pub async fn stub_core() -> (SocketAddr, Arc<CoreState>) {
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

    async fn approvals(
        State(state): State<Arc<CoreState>>,
        headers: axum::http::HeaderMap,
        Json(body): Json<Value>,
    ) -> axum::response::Response {
        use axum::response::IntoResponse;

        if !authorised(&headers, &state) {
            return axum::http::StatusCode::UNAUTHORIZED.into_response();
        }
        state.approval_requests.lock().await.push(body);
        match state.approval_reply.lock().await.clone() {
            Some(reply) => Json(reply).into_response(),
            None => (axum::http::StatusCode::INTERNAL_SERVER_ERROR, "boom").into_response(),
        }
    }

    async fn approval_results(
        State(state): State<Arc<CoreState>>,
        headers: axum::http::HeaderMap,
        Json(body): Json<Value>,
    ) -> axum::response::Response {
        use axum::response::IntoResponse;

        if !authorised(&headers, &state) {
            return axum::http::StatusCode::UNAUTHORIZED.into_response();
        }
        state.approval_result_reads.lock().await.push(body);
        {
            let mut left = state.approval_result_failures.lock().await;
            if *left > 0 {
                *left -= 1;
                return (axum::http::StatusCode::INTERNAL_SERVER_ERROR, "boom").into_response();
            }
        }
        match state.approval_results.lock().await.pop_front() {
            Some(result) => {
                let seq = state.seq_out.fetch_add(1, Ordering::SeqCst) + 1;
                Json(json!({"result": result, "seq": seq})).into_response()
            }
            None => Json(json!({"result": null})).into_response(),
        }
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
        .route(
            "/internal/edge/devices/{device_id}/approvals",
            post(approvals),
        )
        .route(
            "/internal/edge/devices/{device_id}/approval-results",
            post(approval_results),
        )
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

pub async fn start_gateway(core: SocketAddr) -> SocketAddr {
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
pub async fn next_frame(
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

pub async fn connect(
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

/// Completes the handshake and returns once `hello` has arrived.
///
/// The three tests below need the same five steps; repeating them a third time
/// is how one of them ends up subtly different from the others.
pub async fn attach(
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

pub type Socket =
    tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<tokio::net::TcpStream>>;

/// The handshake, with extra members on the `auth` frame (the host's sequence
/// marks). Returns the socket and the `hello`.
pub async fn attach_with(gateway: SocketAddr, auth_extra: Value) -> (Socket, Value) {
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

pub async fn send_json(socket: &mut Socket, frame: Value) {
    socket
        .send(Message::Text(frame.to_string().into()))
        .await
        .expect("the frame must send");
}

/// Poll `check` until it holds or 5 s pass.
pub async fn eventually<F, Fut>(what: &str, mut check: F)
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
