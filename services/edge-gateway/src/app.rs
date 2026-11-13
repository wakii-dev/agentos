//! The HTTP surface of the gateway.
//!
//! | Route | Purpose |
//! |---|---|
//! | `GET /healthz` | liveness/readiness probe |
//! | `GET /metrics` | Prometheus scrape (`agentos_edge_*`) |
//! | `GET /edge/connect` | the device channel (WebSocket upgrade) |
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
use axum::extract::ws::WebSocketUpgrade;
use axum::extract::{MatchedPath, Query, Request, State};
use axum::http::{HeaderMap, HeaderName, StatusCode, header};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use serde::{Deserialize, Serialize};
use tracing::{error, warn};

use crate::channel::{
    Channel, ChannelError, MAX_FRAME_BYTES, MAX_MESSAGE_BYTES, MAX_WRITE_BUFFER_BYTES, refusal,
};
use crate::config::ChannelConfig;
use crate::metrics::{METHOD_OTHER, Metrics, ROUTE_UNMATCHED, TEXT_CONTENT_TYPE};
use crate::{SERVICE_NAME, VERSION};

/// Shared, cheap to clone: the registry and the channel live behind an [`Arc`].
#[derive(Clone, Debug)]
pub struct AppState {
    metrics: Arc<Metrics>,
    channel: Option<Arc<Channel>>,
}

impl AppState {
    /// The operational surface only — `/healthz` and `/metrics`.
    ///
    /// Used by the tests that exercise those two routes. A *running* process
    /// always has a channel, because [`crate::config::Config::from_env`] refuses
    /// to produce a configuration without the credentials the channel needs, so
    /// the `None` case below cannot be reached by a mis-deploy.
    pub fn new() -> prometheus::Result<Self> {
        Ok(Self {
            metrics: Arc::new(Metrics::new(VERSION)?),
            channel: None,
        })
    }

    /// The full surface, with the device channel attached.
    pub fn with_channel(config: &ChannelConfig) -> Result<Self, StartupError> {
        let metrics = Arc::new(Metrics::new(VERSION)?);
        let channel = Channel::new(config, Arc::clone(&metrics))?;
        Ok(Self {
            metrics,
            channel: Some(Arc::new(channel)),
        })
    }

    pub fn metrics(&self) -> &Metrics {
        &self.metrics
    }

    pub fn channel(&self) -> Option<&Arc<Channel>> {
        self.channel.as_ref()
    }
}

/// Why the application state could not be built.
#[derive(Debug, thiserror::Error)]
pub enum StartupError {
    #[error("the metric registry could not be built: {0}")]
    Metrics(#[from] prometheus::Error),
    #[error("the device channel could not be built: {0}")]
    Channel(#[from] crate::channel::ChannelError),
}

/// Assembles the router. The metrics middleware is attached with
/// [`axum::Router::layer`] so it runs *after* routing and can therefore read
/// the matched route from the request extensions.
pub fn router(state: AppState) -> Router {
    Router::new()
        .route("/healthz", get(healthz))
        .route("/metrics", get(metrics))
        .route("/edge/connect", get(edge_connect))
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

/// Where a WebSocket client may carry its token. One credential, two places to
/// put it — never two kinds of credential.
#[derive(Debug, Deserialize)]
pub struct ConnectParams {
    /// The machine this socket is for.
    pub device_id: String,
    /// Fallback for clients that cannot set headers on an upgrade request.
    #[serde(default)]
    pub access_token: Option<String>,
}

/// `GET /edge/connect` — authorise, then upgrade.
///
/// The order matters: the token and the device row are checked while this is
/// still an HTTP request, so a caller who is not this machine's owner gets a
/// 401/403 and never reaches the socket. Only then is the upgrade accepted, and
/// the Ed25519 challenge runs on the socket (it needs two round trips, which an
/// HTTP handshake does not have).
async fn edge_connect(
    State(state): State<AppState>,
    Query(params): Query<ConnectParams>,
    headers: HeaderMap,
    upgrade: WebSocketUpgrade,
) -> Response {
    let Some(channel) = state.channel().cloned() else {
        // Unreachable in a running process: configuration is required at
        // startup. Loud rather than a silent 404, so a future wiring mistake
        // cannot look like "the route does not exist".
        error!("/edge/connect reached with no channel configured");
        return (
            StatusCode::SERVICE_UNAVAILABLE,
            "the device channel is not configured\n",
        )
            .into_response();
    };

    let token = bearer_token(&headers)
        .or(params.access_token.as_deref())
        .unwrap_or_default()
        .to_owned();

    let device = match channel.authorize(&params.device_id, &token).await {
        Ok(device) => device,
        Err(error) => {
            let (_, label) = error.close();
            state.metrics().record_connection(label);
            warn!(device_id = %params.device_id, %error, "channel refused before upgrade");
            return refusal_response(&error);
        }
    };

    upgrade
        // Bound what one authenticated machine can make this pod hold. The
        // transport defaults (64 MiB per message, unlimited write buffer) are
        // sized for file transfer; this is a control channel and the gateway's
        // whole job is to hold many connections at once.
        .max_message_size(MAX_MESSAGE_BYTES)
        .max_frame_size(MAX_FRAME_BYTES)
        .max_write_buffer_size(MAX_WRITE_BUFFER_BYTES)
        .on_upgrade(move |socket| channel.serve(socket, device))
}

/// The HTTP answer to a pre-upgrade refusal (A5).
///
/// * A missing, invalid, expired or superseded token — or a core that could not
///   be asked — is **401** with one body for every cause: "get a new token and
///   try again" is all a caller without a valid credential learns.
/// * A valid credential **for this very device** whose machine is not usable is
///   **403** with `X-Edge-Refusal: revoked|not_owner|unknown`. The host keys
///   "stop dialling and forget the link" on it; without the distinction it kept
///   re-dialling a revoked machine forever, reading the 401 as an expired token.
pub(crate) fn refusal_response(error: &ChannelError) -> Response {
    match error.refusal() {
        Some(reason) => (
            StatusCode::FORBIDDEN,
            [(HeaderName::from_static(refusal::HEADER), reason)],
            "forbidden\n",
        )
            .into_response(),
        None => (StatusCode::UNAUTHORIZED, "unauthorized\n").into_response(),
    }
}

/// `Authorization: Bearer <token>`, or `None`.
fn bearer_token(headers: &HeaderMap) -> Option<&str> {
    headers
        .get(header::AUTHORIZATION)?
        .to_str()
        .ok()?
        .strip_prefix("Bearer ")
        .map(str::trim)
        .filter(|token| !token.is_empty())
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

    fn headers_with(value: &str) -> HeaderMap {
        let mut headers = HeaderMap::new();
        headers.insert(header::AUTHORIZATION, value.parse().expect("valid header"));
        headers
    }

    #[test]
    fn a_bearer_token_is_read_from_the_authorization_header() {
        assert_eq!(
            bearer_token(&headers_with("Bearer abc.def.ghi")),
            Some("abc.def.ghi")
        );
    }

    /// Anything that is not a bearer token is NOT a token. Accepting `Basic`
    /// here would quietly add a second credential kind to the channel.
    #[test]
    fn another_authorization_scheme_is_not_a_token() {
        assert_eq!(bearer_token(&headers_with("Basic dXNlcjpwYXNz")), None);
        assert_eq!(bearer_token(&headers_with("Bearer ")), None);
        assert_eq!(bearer_token(&HeaderMap::new()), None);
    }

    /// A5: a refusal about the MACHINE is a 403 the host can act on; a refusal
    /// about the TOKEN stays a plain 401. Red if the handler goes back to one
    /// 401 for everything (the host then re-dials a revoked machine forever).
    #[test]
    fn a_machine_refusal_is_a_403_with_its_reason_and_a_token_refusal_stays_401() {
        use crate::auth::AuthError;

        for (error, reason) in [
            (ChannelError::NotActive, "revoked"),
            (ChannelError::NotOwner, "not_owner"),
            (ChannelError::UnknownDevice, "unknown"),
        ] {
            let response = refusal_response(&error);
            assert_eq!(response.status(), StatusCode::FORBIDDEN, "{error}");
            assert_eq!(
                response
                    .headers()
                    .get("x-edge-refusal")
                    .map(|v| v.to_str().unwrap()),
                Some(reason),
                "{error}"
            );
        }
        for error in [
            ChannelError::Auth(AuthError::TokenMissing),
            ChannelError::Auth(AuthError::CredentialSuperseded),
        ] {
            let response = refusal_response(&error);
            assert_eq!(response.status(), StatusCode::UNAUTHORIZED, "{error}");
            assert!(
                response.headers().get("x-edge-refusal").is_none(),
                "{error}"
            );
        }
    }
}
