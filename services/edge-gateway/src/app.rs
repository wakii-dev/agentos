//! The HTTP surface of the gateway.
//!
//! Two routes today, both of them operational:
//!
//! | Route | Purpose |
//! |---|---|
//! | `GET /healthz` | liveness/readiness probe |
//! | `GET /metrics` | Prometheus scrape (`agentos_edge_*`) |
//!
//! Paths are registered **bare**: the ingress rewrites `/api(/|$)(.*)` to
//! `/$2`, so a route declared as `/healthz` is reached at `/api/healthz` from
//! outside and registering `/api/healthz` here would make it unreachable.
//!
//! **Neither route is authenticated, and that is a deliberate, bounded
//! choice**: a probe cannot carry a token and a scrape comes from inside the
//! namespace. The consequence is that the ingress MUST NOT expose `/metrics`
//! publicly — it is an inventory of the service. The device channel added in
//! T-7 (`/edge/connect`) is the opposite: default-DENY, Keycloak token plus an
//! EdDSA device signature (ADR-0066 §3–§4).

use std::sync::Arc;
use std::time::Instant;

use axum::Json;
use axum::Router;
use axum::extract::{MatchedPath, Request, State};
use axum::http::{StatusCode, header};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use serde::Serialize;
use tracing::error;

use crate::metrics::{METHOD_OTHER, Metrics, ROUTE_UNMATCHED, TEXT_CONTENT_TYPE};
use crate::{SERVICE_NAME, VERSION};

/// Shared, cheap to clone: the registry lives behind an [`Arc`].
#[derive(Clone, Debug)]
pub struct AppState {
    metrics: Arc<Metrics>,
}

impl AppState {
    /// Builds the state, which means building the metric registry.
    pub fn new() -> prometheus::Result<Self> {
        Ok(Self {
            metrics: Arc::new(Metrics::new(VERSION)?),
        })
    }

    pub fn metrics(&self) -> &Metrics {
        &self.metrics
    }
}

/// Assembles the router. The metrics middleware is attached with
/// [`axum::Router::layer`] so it runs *after* routing and can therefore read
/// the matched route from the request extensions.
pub fn router(state: AppState) -> Router {
    Router::new()
        .route("/healthz", get(healthz))
        .route("/metrics", get(metrics))
        .layer(middleware::from_fn_with_state(
            state.clone(),
            record_request,
        ))
        .with_state(state)
}

/// Body of `GET /healthz`. Static today: the process either answers or it does
/// not. When T-7 adds Redis and the outbox, readiness has to reflect them, and
/// this is the place that changes.
#[derive(Debug, Serialize)]
struct Health {
    status: &'static str,
    service: &'static str,
    version: &'static str,
}

async fn healthz() -> Json<Health> {
    Json(Health {
        status: "ok",
        service: SERVICE_NAME,
        version: VERSION,
    })
}

async fn metrics(State(state): State<AppState>) -> Response {
    match state.metrics().encode() {
        Ok(body) => ([(header::CONTENT_TYPE, TEXT_CONTENT_TYPE)], body).into_response(),
        Err(error) => {
            // A scrape that silently returns nothing reads as "no traffic".
            // Say it out loud instead.
            error!(%error, "could not encode the metric registry");
            (
                StatusCode::INTERNAL_SERVER_ERROR,
                "metric encoding failed\n",
            )
                .into_response()
        }
    }
}

async fn record_request(State(state): State<AppState>, request: Request, next: Next) -> Response {
    let route = request
        .extensions()
        .get::<MatchedPath>()
        .map_or_else(|| ROUTE_UNMATCHED.to_owned(), |m| m.as_str().to_owned());
    let method = method_label(request.method().as_str());

    let started = Instant::now();
    let response = next.run(request).await;

    state.metrics().observe_request(
        &route,
        method,
        response.status().as_str(),
        started.elapsed(),
    );
    response
}

/// Folds the HTTP verb onto a fixed set. The verb is caller-controlled and
/// `http` accepts extension methods, so passing it through would hand an
/// outsider the ability to create unbounded label values.
fn method_label(method: &str) -> &'static str {
    match method {
        "GET" => "GET",
        "HEAD" => "HEAD",
        "POST" => "POST",
        "PUT" => "PUT",
        "PATCH" => "PATCH",
        "DELETE" => "DELETE",
        "OPTIONS" => "OPTIONS",
        "TRACE" => "TRACE",
        "CONNECT" => "CONNECT",
        _ => METHOD_OTHER,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_standard_verb_keeps_its_name() {
        assert_eq!(method_label("GET"), "GET");
        assert_eq!(method_label("DELETE"), "DELETE");
    }

    #[test]
    fn an_invented_verb_cannot_create_a_new_label_value() {
        assert_eq!(method_label("WHATEVER"), METHOD_OTHER);
        assert_eq!(method_label("get"), METHOD_OTHER);
    }
}
