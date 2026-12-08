//! Golden 2 (leave request) end to end THROUGH THE COWORK HOST — live cluster.
//!
//! `#[ignore]` by default: it needs the kind cluster `agentos` up, seeded, with the
//! MCP mocks applied (same preconditions as `scripts/golden2-leave.sh`). Run with
//!
//! ```text
//! cargo test --test golden2_host_e2e -- --ignored --nocapture
//! ```
//!
//! What is real here, and what is not:
//!
//! * REAL — every line of host code a user's click goes through: [`OidcConfig`]
//!   with the shipped default issuer, [`PkcePair`] + [`authorize_url`], the
//!   one-shot [`LoopbackRedirect`] on 127.0.0.1, [`exchange_code`] against the real
//!   Keycloak, [`HostState`] adopting/renewing the session, and [`CoreClient`] (the
//!   pinned-DNS, sandbox-only TLS client) calling `POST /api/chat`,
//!   `GET /api/approvals`, `POST /api/approvals/{id}/decide`, `GET /api/runs/{id}`
//!   through the ingress.
//! * EMULATED — only the human in the system browser: this test reads Keycloak's
//!   login form and posts the demo credentials, then follows the redirect to the
//!   host's loopback listener exactly as a browser would. (The OS browser cannot
//!   resolve `agentos.test` without an `/etc/hosts` line — TD-0469.)
//!
//! No token, code, verifier or password is ever printed.

use std::collections::BTreeMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use cowork::HostState;
use cowork::auth::{self, LoopbackRedirect, OidcConfig, PkcePair, Tokens};
use cowork::http::{self, CoreClient, HostConfig};
use cowork::keychain::{KeychainError, Secret, TokenStore};
use serde_json::{Value, json};

const USER: (&str, &str) = ("finance.lead", "demo");
const MANAGER: (&str, &str) = ("finance.approver", "demo");
const WORKFLOW_LABEL: &str = "workflow:wf_leave_request";
const QUESTION: &str = "1 năm nghỉ phép bao nhiêu ngày?";
const REQUEST: &str = "log giúp nghỉ phép thứ 3 tuần sau";

/// In-memory refresh-token custody, so this test never touches the user's real
/// keychain entry (the installed app owns that one).
#[derive(Default)]
struct MemoryStore(Mutex<Option<String>>);

impl TokenStore for MemoryStore {
    fn save_refresh(&self, token: &Secret) -> Result<(), KeychainError> {
        *self.0.lock().unwrap() = Some(token.expose().to_string());
        Ok(())
    }
    fn load_refresh(&self) -> Result<Option<Secret>, KeychainError> {
        Ok(self.0.lock().unwrap().clone().map(Secret::new))
    }
    fn clear(&self) -> Result<(), KeychainError> {
        *self.0.lock().unwrap() = None;
        Ok(())
    }
}

fn step(name: &str, detail: impl AsRef<str>) {
    println!("[{name}] PASS {}", detail.as_ref());
}

/// The browser's side of the login: GET the authorize URL, post the credentials
/// into Keycloak's form, and deliver the redirect to the host's loopback.
async fn browser_login(authorize: &str, who: (&str, &str)) {
    let host = url::Url::parse(authorize)
        .unwrap()
        .host_str()
        .unwrap()
        .to_string();
    let browser = http::apply_host_policy(
        reqwest::Client::builder().redirect(reqwest::redirect::Policy::none()),
        &host,
    )
    .build()
    .unwrap();

    let page = browser
        .get(authorize)
        .send()
        .await
        .expect("authorize request");
    assert_eq!(
        page.status(),
        200,
        "authorize endpoint must render the login page"
    );
    let mut cookies: BTreeMap<String, String> = BTreeMap::new();
    for value in page.headers().get_all("set-cookie") {
        let pair = value
            .to_str()
            .unwrap()
            .split(';')
            .next()
            .unwrap()
            .to_string();
        if let Some((name, val)) = pair.split_once('=') {
            cookies.insert(name.to_string(), val.to_string());
        }
    }
    let html = page.text().await.unwrap();
    let marker = "id=\"kc-form-login\"";
    let form_at = html.find(marker).expect("Keycloak login form");
    let action_at = html[form_at..].find("action=\"").unwrap() + form_at + 8;
    let action_end = html[action_at..].find('"').unwrap() + action_at;
    let action = html[action_at..action_end].replace("&amp;", "&");
    assert!(
        action.starts_with("https://agentos.test:8443/auth/"),
        "form posts to the public base"
    );

    let cookie_header = cookies
        .iter()
        .map(|(k, v)| format!("{k}={v}"))
        .collect::<Vec<_>>()
        .join("; ");
    let posted = browser
        .post(&action)
        .header("Cookie", cookie_header)
        .form(&[
            ("username", who.0),
            ("password", who.1),
            ("credentialId", ""),
        ])
        .send()
        .await
        .expect("login post");
    assert_eq!(
        posted.status(),
        302,
        "credentials accepted → redirect to the app"
    );
    let location = posted.headers()["location"].to_str().unwrap().to_string();
    assert!(
        location.starts_with("http://127.0.0.1:"),
        "redirect goes to the loopback only"
    );
    // Deliver it like a browser would; the host's listener answers this request.
    reqwest::Client::new()
        .get(&location)
        .send()
        .await
        .expect("loopback delivery");
}

/// Full PKCE login through the host's own code, returning an adopted session.
async fn login(who: (&str, &str)) -> HostState {
    let config = OidcConfig::from_env().expect("shipped default issuer must be usable");
    assert_eq!(config.issuer(), auth::DEFAULT_ISSUER);
    let pkce = PkcePair::generate();
    let state = auth::random_token();
    let redirect = LoopbackRedirect::bind().expect("loopback listener on 127.0.0.1");
    let redirect_uri = redirect.redirect_uri().to_string();
    let authorize = auth::authorize_url(&config, &pkce, &state, &redirect_uri)
        .expect("authorize url")
        .to_string();

    let expected_state = state.clone();
    let ticket = auth::LoginGate::default().begin();
    let waiter = std::thread::spawn(move || redirect.wait_for_code(&expected_state, &ticket));
    browser_login(&authorize, who).await;
    let code = waiter
        .join()
        .unwrap()
        .expect("code delivered with the matching state");

    let oidc = auth::oidc_client(&config).unwrap();
    let tokens: Tokens = auth::exchange_code(&oidc, &config, &code, &pkce.verifier, &redirect_uri)
        .await
        .expect("code + verifier exchanged (public client, no secret)");
    assert!(
        tokens.refresh.is_some(),
        "a refresh token keeps the working day going"
    );

    let core = CoreClient::new(HostConfig::from_env().unwrap()).unwrap();
    let host = HostState::new(core, Box::new(MemoryStore::default()));
    let status = host.adopt(tokens).expect("session adopted");
    assert!(status.authenticated);
    step(
        "login",
        format!("{} via PKCE S256 + loopback, session adopted", who.0),
    );
    host
}

struct Turn {
    text: String,
    cards: Vec<Value>,
}

impl Turn {
    fn card(&self, kind: &str) -> Option<&Value> {
        self.cards.iter().find(|c| c["card"] == kind)
    }
}

/// One `POST /chat` turn through the host client; parses the AI-SDK frames.
async fn chat(host: &HostState, body: Value, idempotency: Option<String>) -> Turn {
    let bearer = host.bearer().await.expect("bearer");
    let mut headers = vec![("Content-Type", "application/json".to_string())];
    if let Some(key) = idempotency {
        headers.push(("Idempotency-Key", key));
    }
    let request = host
        .core()
        .stream_request(reqwest::Method::POST, &["chat"], &bearer, &headers)
        .unwrap()
        .body(body.to_string());
    let response = host
        .core()
        .send("e2e_chat", request)
        .await
        .expect("POST /chat 2xx");
    assert_eq!(
        response.headers()["x-vercel-ai-ui-message-stream"],
        "v1",
        "AI SDK UI message stream header"
    );
    let raw = response.text().await.unwrap();
    let mut turn = Turn {
        text: String::new(),
        cards: Vec::new(),
    };
    for line in raw.lines() {
        let Some(data) = line.strip_prefix("data: ") else {
            continue;
        };
        if data == "[DONE]" {
            continue;
        }
        let frame: Value = serde_json::from_str(data).expect("every frame is JSON");
        match frame["type"].as_str() {
            Some("text-delta") => turn.text.push_str(frame["delta"].as_str().unwrap_or("")),
            Some("data-chat_card") => turn.cards.push(frame["data"].clone()),
            Some("error") => panic!("stream error frame: {}", frame["errorText"]),
            _ => {}
        }
    }
    turn
}

async fn get_json(host: &HostState, segments: &[&str], query: &[(&str, &str)]) -> Value {
    let bearer = host.bearer().await.unwrap();
    let request = host
        .core()
        .request(reqwest::Method::GET, segments, &bearer, &[])
        .unwrap()
        .query(query);
    host.core()
        .send("e2e_get", request)
        .await
        .unwrap()
        .json()
        .await
        .unwrap()
}

fn next_tuesday_vn() -> String {
    // Same rule the backend applies in code: "thứ 3 tuần sau" in Asia/Ho_Chi_Minh.
    let out = std::process::Command::new("python3")
        .args([
            "-c",
            "import datetime as d,zoneinfo as z;t=d.datetime.now(z.ZoneInfo('Asia/Ho_Chi_Minh')).date();\
             m=t-d.timedelta(days=t.weekday());print(m+d.timedelta(days=8))",
        ])
        .output()
        .unwrap();
    String::from_utf8(out.stdout).unwrap().trim().to_string()
}

#[tokio::test(flavor = "current_thread")]
#[ignore = "needs the live kind cluster `agentos` (see module docs)"]
async fn golden2_leave_request_through_the_cowork_host() {
    let user = login(USER).await;

    // The session keeper's path: renew from the stored refresh token.
    let renewed = user
        .renew()
        .await
        .expect("refresh_token grant through the host");
    assert!(renewed.authenticated);
    step("renew", format!("expires_in_s={:?}", renewed.expires_in_s));

    let conv = format!("conv_e2e_{}", &auth::random_token()[..10]);
    let conv = conv.replace(|c: char| !c.is_ascii_alphanumeric() && c != '_', "x");

    // b1–b4: KB answer, held until verified, with citation + chip.
    let t1 = chat(
        &user,
        json!({"surface":"cowork","conversation_id":conv,"message":{"kind":"text","text":QUESTION}}),
        None,
    )
    .await;
    assert!(
        t1.text.contains("12"),
        "KB answer carries the 12 days: {:?}",
        t1.text
    );
    let citation = t1.card("citation").expect("citation card");
    let chips = t1.card("next_steps").expect("next_steps card");
    assert!(
        chips["options"]
            .as_array()
            .unwrap()
            .iter()
            .any(|o| o["id"] == WORKFLOW_LABEL),
        "chip is the intent label, so it is clickable"
    );
    step(
        "b1-b4",
        format!(
            "12 ngày + citation '{}' + chip",
            citation["title"].as_str().unwrap_or("")
        ),
    );

    // b5–b7: the request → typed form (T1 ON) or clarify → chip → form (T1 OFF).
    let mut t2 = chat(
        &user,
        json!({"surface":"cowork","conversation_id":conv,"message":{"kind":"text","text":REQUEST}}),
        None,
    )
    .await;
    if t2.card("form").is_none() {
        let clarify = t2.card("clarify").expect("form or clarify");
        let of_turn = clarify["turn_id"].as_str().unwrap().to_string();
        t2 = chat(
            &user,
            json!({"surface":"cowork","conversation_id":conv,
                   "message":{"kind":"chip","of_turn":of_turn,"chip_id":WORKFLOW_LABEL}}),
            None,
        )
        .await;
        step("b6", "T1 OFF → clarify → chip pinned the label");
    }
    let form = t2.card("form").expect("typed form");
    let start = form["fields"]
        .as_array()
        .unwrap()
        .iter()
        .find(|f| f["name"] == "start_date")
        .expect("start_date field");
    let expected = next_tuesday_vn();
    assert_eq!(
        start["value"],
        expected.as_str(),
        "date computed by code, not by the model"
    );
    assert_eq!(start["source"], "derived");
    let form_turn = form["turn_id"].as_str().unwrap().to_string();
    step("b5-b7", format!("form start_date={expected} (derived)"));

    // b8: form → confirm card bound to plan_hash → confirm starts the run.
    let t3 = chat(
        &user,
        json!({"surface":"cowork","conversation_id":conv,"message":{"kind":"form","of_turn":form_turn,
               "form_id":WORKFLOW_LABEL,
               "values":{"start_date":expected,"days":1,"reason":"việc gia đình","leave_type":"annual"}}}),
        None,
    )
    .await;
    let confirm = t3
        .card("confirm")
        .expect("confirm card before anything runs");
    assert_eq!(confirm["effects"], "write");
    let plan_hash = confirm["plan_hash"].as_str().unwrap().to_string();
    let confirm_turn = confirm["turn_id"].as_str().unwrap().to_string();
    assert!(plan_hash.starts_with("sha256:"));

    let t4 = chat(
        &user,
        json!({"surface":"cowork","conversation_id":conv,"message":{"kind":"confirm","of_turn":confirm_turn,
               "plan_hash":plan_hash,"decision":"approve"}}),
        Some(format!("e2e-host-{}", &auth::random_token()[..12])),
    )
    .await;
    let run = t4.card("run_status").expect("run_status card");
    let run_id = run["run_id"].as_str().unwrap().to_string();
    step(
        "b8",
        format!("plan_hash confirmed → {run_id} phase={}", run["phase"]),
    );

    // b12: the manager signs in through the SAME host code and finds the request.
    let manager = login(MANAGER).await;
    let deadline = Instant::now() + Duration::from_secs(120);
    let approval_id = loop {
        let rows = get_json(&manager, &["approvals"], &[("status", "pending")]).await;
        if let Some(row) = rows
            .as_array()
            .unwrap()
            .iter()
            .find(|r| r["run_id"] == run_id.as_str())
        {
            assert_eq!(row["approver_role"], "finance.approver");
            let source = row["payload_json"]["manager"]["source"]
                .as_str()
                .unwrap_or("-")
                .to_string();
            step(
                "b12",
                format!("approval for {run_id} in the manager's inbox (manager.source={source})"),
            );
            break row["approval_id"].as_str().unwrap().to_string();
        }
        assert!(
            Instant::now() < deadline,
            "approval never reached the manager"
        );
        tokio::time::sleep(Duration::from_secs(2)).await;
    };

    // The requester cannot decide their own request.
    let bearer = user.bearer().await.unwrap();
    let selfie = user
        .core()
        .request(
            reqwest::Method::POST,
            &["approvals", &approval_id, "decide"],
            &bearer,
            &[],
        )
        .unwrap()
        .json(&json!({"status":"approved"}));
    let denied = user.core().send("e2e_self_decide", selfie).await;
    assert!(
        matches!(denied, Err(ref e) if e.status() == Some(403)),
        "requester must get 403 on decide, got {denied:?}"
    );
    step("b12", "requester → 403 on decide (no approvals.decide)");

    // b13: the manager approves.
    let bearer = manager.bearer().await.unwrap();
    let decide = manager
        .core()
        .request(
            reqwest::Method::POST,
            &["approvals", &approval_id, "decide"],
            &bearer,
            &[],
        )
        .unwrap()
        .json(&json!({"status":"approved"}));
    manager
        .core()
        .send("e2e_decide", decide)
        .await
        .expect("decide 2xx");
    step("b13", format!("{approval_id} approved by {}", MANAGER.0));

    // b14–b15: the run finishes with the SSC ticket, seen by the requester.
    let deadline = Instant::now() + Duration::from_secs(180);
    loop {
        let row = get_json(&user, &["runs", &run_id], &[]).await;
        let status = row["status"].as_str().unwrap_or("").to_string();
        if status == "succeeded" {
            let dump = row.to_string();
            assert!(dump.contains("SSC-"), "ticket id on the finished run");
            step("b14-b15", format!("{run_id} succeeded with an SSC ticket"));
            break;
        }
        assert!(
            !matches!(status.as_str(), "failed" | "cancelled" | "degraded"),
            "run ended {status}: {}",
            row["error"]
        );
        assert!(
            Instant::now() < deadline,
            "run did not finish (last status {status})"
        );
        tokio::time::sleep(Duration::from_secs(2)).await;
    }

    user.sign_out().unwrap();
    manager.sign_out().unwrap();
    println!("\nGOLDEN 2 THROUGH THE COWORK HOST — ALL PASS");
}
