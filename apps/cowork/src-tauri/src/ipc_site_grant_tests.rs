//! Q1 "Cho phép Cowork đọc <origin>?": the question the host shows is the one
//! it validated, the answer must match it once, and "allow" stores a grant.

use super::*;

#[test]
fn an_origin_is_normalised_like_the_server_and_anything_else_is_refused() {
    for (raw, want) in [
        ("https://www.page-site.vn", "https://www.page-site.vn"),
        ("https://WWW.Page-Site.VN/", "https://www.page-site.vn"),
        ("https://www.page-site.vn:443", "https://www.page-site.vn"),
        ("http://intranet.vn:8080", "http://intranet.vn:8080"),
        ("https://bücher.example", "https://xn--bcher-kva.example"),
        ("https://www.page-site.vn.", "https://www.page-site.vn"),
    ] {
        assert_eq!(normalise_origin(raw).unwrap(), want, "{raw}");
    }
    for bad in [
        "",
        "www.page-site.vn",
        "ftp://files.vn",
        "javascript:alert(1)",
        "https://www.page-site.vn/post/1",
        "https://www.page-site.vn/?q=1",
        "https://www.page-site.vn/#top",
        "https://user:pw@www.page-site.vn",
        "https://www.page-site.vn /",
        "https://www.page-site.vn:99999",
    ] {
        let err = normalise_origin(bad).unwrap_err();
        assert_eq!(err.code(), "invalid_request", "{bad}");
    }
}

#[test]
fn an_answer_must_be_to_the_question_the_host_asked_and_only_once() {
    let asked = ask("prq_once", "https://Once.vn/").unwrap();
    assert_eq!(
        serde_json::to_value(&asked).unwrap(),
        serde_json::json!({ "requestId": "prq_once", "origin": "https://once.vn" })
    );
    // RED when `take` stops matching the origin: the decision window could grant
    // a site the person was never shown.
    assert_eq!(
        take("prq_once", "https://other.vn").unwrap_err().code(),
        "invalid_request"
    );
    assert_eq!(
        take("prq_never", "https://once.vn").unwrap_err().code(),
        "invalid_request"
    );
    assert_eq!(take("prq_once", "https://once.vn/").unwrap(), asked);
    // RED when `take` stops consuming: one "allow" would answer twice.
    assert!(take("prq_once", "https://once.vn").is_err());
    // A hostile request id never becomes a question.
    assert!(ask("../x", "https://once.vn").is_err());
}

#[test]
fn the_open_questions_are_bounded() {
    for n in 0..(MAX_PENDING + 4) {
        ask(&format!("prq_bound_{n}"), "https://bound.vn").unwrap();
    }
    assert!(
        take("prq_bound_0", "https://bound.vn").is_err(),
        "the oldest was dropped"
    );
    let last = format!("prq_bound_{}", MAX_PENDING + 3);
    assert!(take(&last, "https://bound.vn").is_ok());
}

#[test]
fn the_decided_event_is_the_shape_the_main_window_reads() {
    let decided = SiteDecided {
        request_id: "prq_1".into(),
        origin: "https://a.vn".into(),
        granted: false,
    };
    assert_eq!(
        serde_json::to_value(decided).unwrap(),
        serde_json::json!({ "requestId": "prq_1", "origin": "https://a.vn", "granted": false })
    );
}

/// A one-shot core on the loopback: answers `status` + `body`, returns the request.
async fn fake_core(status: u16, body: &'static str) -> (u16, tokio::task::JoinHandle<String>) {
    use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    let handle = tokio::spawn(async move {
        let (mut stream, _) = listener.accept().await.unwrap();
        let mut raw = Vec::new();
        let mut chunk = [0u8; 4096];
        loop {
            let n = stream.read(&mut chunk).await.unwrap();
            raw.extend_from_slice(&chunk[..n]);
            let text = String::from_utf8_lossy(&raw).to_string();
            if let Some(head_end) = text.find("\r\n\r\n") {
                let length: usize = text[..head_end]
                    .to_ascii_lowercase()
                    .lines()
                    .find_map(|l| l.strip_prefix("content-length:"))
                    .and_then(|v| v.trim().parse().ok())
                    .unwrap_or(0);
                if raw.len() >= head_end + 4 + length || n == 0 {
                    break;
                }
            }
            if n == 0 {
                break;
            }
        }
        let reason = if status < 300 { "OK" } else { "Error" };
        let response = format!(
            "HTTP/1.1 {status} {reason}\r\ncontent-type: application/json\r\ncontent-length: {}\r\nconnection: close\r\n\r\n{body}",
            body.len()
        );
        let _ = stream.write_all(response.as_bytes()).await;
        String::from_utf8_lossy(&raw).to_string()
    });
    (port, handle)
}

fn core(port: u16) -> crate::http::CoreClient {
    let config = crate::http::HostConfig::new(&format!("http://127.0.0.1:{port}/api")).unwrap();
    crate::http::CoreClient::new(config).unwrap()
}

#[tokio::test]
async fn allow_posts_a_site_grant_with_the_bearer() {
    let (port, server) = fake_core(
        201,
        r#"{"grant":{"grant_id":"dsg_0123456789abcdef","origin":"https://a.vn","scope":"read"},"created":true,"policy_versions":{},"applies_on_reconnect":true}"#,
    )
    .await;
    grant(&core(port), "bearer-x", "https://a.vn")
        .await
        .unwrap();
    let request = server.await.unwrap();
    assert!(
        request.starts_with("POST /api/devices/site-grants "),
        "{request}"
    );
    assert!(
        request
            .to_ascii_lowercase()
            .contains("authorization: bearer bearer-x"),
        "{request}"
    );
    assert!(
        request.ends_with(r#"{"origin":"https://a.vn"}"#),
        "{request}"
    );
}

#[tokio::test]
async fn an_answer_that_names_no_grant_or_an_error_is_not_granted() {
    let (port, _server) = fake_core(200, r#"{"created":true}"#).await;
    let err = grant(&core(port), "b", "https://a.vn").await.unwrap_err();
    assert_eq!(err.code(), "host");
    let (port, _server) = fake_core(409, r#"{"detail":"Quá nhiều trang"}"#).await;
    assert!(grant(&core(port), "b", "https://a.vn").await.is_err());
}

#[test]
fn only_a_server_grant_id_is_accepted() {
    assert_eq!(
        grant_id("dsg_0123456789abcdef").unwrap(),
        "dsg_0123456789abcdef"
    );
    for bad in [
        "",
        "dsg_",
        "dsg_0123456789abcde",
        "dsg_0123456789abcdef0",
        "dsg_0123456789ABCDEF",
        "dsg_0123456789abcdeg",
        "xsg_0123456789abcdef",
        "dsg_../../devices",
        "dsg_0123456789abcdef/",
    ] {
        assert_eq!(
            grant_id(bad).unwrap_err().code(),
            "invalid_request",
            "{bad}"
        );
    }
}

#[test]
fn the_list_keeps_live_well_formed_grants_and_refuses_an_answer_without_items() {
    let body = serde_json::json!({ "items": [
        { "grant_id": "dsg_0123456789abcdef", "origin": "https://www.facebook.com", "scope": "read",
          "granted_at": "2026-10-20T08:00:00Z", "revoked_at": null },
        { "grant_id": "dsg_1111111111111111", "origin": "https://old.vn", "revoked_at": "2026-10-21T08:00:00Z" },
        { "grant_id": "not-an-id", "origin": "https://a.vn" },
        { "grant_id": "dsg_2222222222222222", "origin": "https://a.vn/path" },
        { "grant_id": "dsg_3333333333333333", "origin": "https://b.vn" },
    ]});
    let rows = read_grants(&body).unwrap();
    assert_eq!(
        serde_json::to_value(&rows).unwrap(),
        serde_json::json!([
            { "grantId": "dsg_0123456789abcdef", "origin": "https://www.facebook.com", "grantedAt": "2026-10-20T08:00:00Z" },
            { "grantId": "dsg_3333333333333333", "origin": "https://b.vn", "grantedAt": null },
        ])
    );
    // RED when a shapeless answer becomes "no grants".
    let err = read_grants(&serde_json::json!({ "detail": "x" })).unwrap_err();
    assert_eq!(err.code(), "host");
}

#[tokio::test]
async fn list_reads_the_route_with_the_bearer() {
    let (port, server) = fake_core(
        200,
        r#"{"items":[{"grant_id":"dsg_0123456789abcdef","origin":"https://a.vn","scope":"read","granted_at":"2026-10-20T08:00:00Z","revoked_at":null}]}"#,
    )
    .await;
    let rows = list(&core(port), "bearer-x").await.unwrap();
    assert_eq!(rows.len(), 1);
    let request = server.await.unwrap();
    assert!(
        request.starts_with("GET /api/devices/site-grants "),
        "{request}"
    );
    assert!(
        request
            .to_ascii_lowercase()
            .contains("authorization: bearer bearer-x"),
        "{request}"
    );
}

#[tokio::test]
async fn revoke_deletes_that_grant_and_maps_errors() {
    let (port, server) = fake_core(
        200,
        r#"{"grant":{"grant_id":"dsg_0123456789abcdef","origin":"https://a.vn","revoked_at":"2026-10-25T08:00:00Z"},"changed":true,"policy_versions":{},"applies_on_reconnect":true}"#,
    )
    .await;
    revoke(&core(port), "bearer-x", "dsg_0123456789abcdef")
        .await
        .unwrap();
    let request = server.await.unwrap();
    assert!(
        request.starts_with("DELETE /api/devices/site-grants/dsg_0123456789abcdef "),
        "{request}"
    );
    assert!(
        request
            .to_ascii_lowercase()
            .contains("authorization: bearer bearer-x")
    );

    // Someone else's / unknown grant: the server's 404 reaches the webview as a code.
    let (port, _server) = fake_core(404, r#"{"detail":"Không tìm thấy"}"#).await;
    let err = revoke(&core(port), "b", "dsg_0123456789abcdef")
        .await
        .unwrap_err();
    assert!(err.to_string().starts_with("status_404"), "{err}");

    // RED when a 200 about another grant counts as this revoke.
    let (port, _server) = fake_core(200, r#"{"grant":{"grant_id":"dsg_ffffffffffffffff"}}"#).await;
    let err = revoke(&core(port), "b", "dsg_0123456789abcdef")
        .await
        .unwrap_err();
    assert_eq!(err.code(), "host");

    // A malformed id never leaves the host.
    let err = revoke(&core(1), "b", "dsg_../x").await.unwrap_err();
    assert_eq!(err.code(), "invalid_request");
}
