//! The HTTP surface, driven through the real router.
//!
//! The router is exercised in-process with `tower::ServiceExt::oneshot`, so
//! routing, the metrics middleware and the handlers are the production ones.
//! What this file cannot prove is that the service works through the ingress —
//! that is a deploy-time check, not a unit test, and it belongs to the E2E step
//! of T-35 once the chart exists.

use axum::Router;
use axum::body::{Body, to_bytes};
use axum::http::{Request, StatusCode, header};
use edge_gateway::app::{AppState, router};
use tower::ServiceExt;

const BODY_LIMIT: usize = 1 << 20;

fn app() -> Router {
    router(AppState::new().expect("the metric registry must build"))
}

async fn get(app: &Router, path: &str) -> (StatusCode, String, String) {
    let request = Request::builder()
        .method("GET")
        .uri(path)
        .body(Body::empty())
        .expect("the test request must be well formed");

    let response = app
        .clone()
        .oneshot(request)
        .await
        .expect("the router is infallible");

    let status = response.status();
    let content_type = response
        .headers()
        .get(header::CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .unwrap_or_default()
        .to_owned();
    let body = to_bytes(response.into_body(), BODY_LIMIT)
        .await
        .expect("the body must be readable");

    (
        status,
        content_type,
        String::from_utf8(body.to_vec()).expect("the body must be UTF-8"),
    )
}

#[tokio::test]
async fn healthz_names_the_service_and_the_running_build() {
    let (status, content_type, body) = get(&app(), "/healthz").await;

    assert_eq!(status, StatusCode::OK);
    assert!(
        content_type.starts_with("application/json"),
        "{content_type}"
    );

    let payload: serde_json::Value = serde_json::from_str(&body).expect("healthz returns JSON");
    assert_eq!(payload["status"], "ok");
    assert_eq!(payload["service"], edge_gateway::SERVICE_NAME);
    assert_eq!(payload["version"], edge_gateway::VERSION);
}

#[tokio::test]
async fn metrics_serves_the_prometheus_text_format() {
    let (status, content_type, body) = get(&app(), "/metrics").await;

    assert_eq!(status, StatusCode::OK);
    assert_eq!(content_type, "text/plain; version=0.0.4");
    assert!(
        body.contains(&format!(
            "agentos_edge_build_info{{version=\"{}\"}} 1",
            edge_gateway::VERSION
        )),
        "{body}"
    );
}

#[tokio::test]
async fn a_served_request_is_counted_against_its_matched_route() {
    let app = app();

    let (status, _, _) = get(&app, "/healthz").await;
    assert_eq!(status, StatusCode::OK);

    let (_, _, body) = get(&app, "/metrics").await;
    assert!(
        body.contains(
            "agentos_edge_http_requests_total{method=\"GET\",route=\"/healthz\",status=\"200\"} 1"
        ),
        "{body}"
    );
    assert!(
        body.contains("agentos_edge_http_request_duration_seconds_count{route=\"/healthz\"} 1"),
        "{body}"
    );
}

/// A 404 must not mint a time series named after the path somebody asked for.
#[tokio::test]
async fn an_unknown_path_is_404_and_shares_one_route_label() {
    let app = app();

    let (status, _, _) = get(&app, "/wp-login.php").await;
    assert_eq!(status, StatusCode::NOT_FOUND);

    let (_, _, body) = get(&app, "/metrics").await;
    assert!(
        body.contains("route=\"unmatched\""),
        "the 404 was not folded onto the bounded label: {body}"
    );
    assert!(
        !body.contains("wp-login"),
        "a caller-chosen path became a label value: {body}",
    );
}

/// Routes are registered bare because the ingress rewrites `/api(/|$)(.*)` to
/// `/$2`. Registering `/api/healthz` here is the mistake this test pins down:
/// it would be reachable at `/api/api/healthz` and nowhere useful.
#[tokio::test]
async fn the_api_prefix_belongs_to_the_ingress_not_to_the_routes() {
    let (status, _, _) = get(&app(), "/api/healthz").await;

    assert_eq!(status, StatusCode::NOT_FOUND);
}
