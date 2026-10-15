//! The `/metrics` surface: one registry, owned by the application state.
//!
//! Every series this service publishes is named `agentos_edge_*` (ADR-0066 §8,
//! ADR-0069 §6). The registry is an instance, not the crate-global default one,
//! so a test can build a server, scrape it and assert on the numbers without
//! colliding with another test running in the same process.
//!
//! Label values are a **bounded set** on purpose. A label fed straight from a
//! request — a raw URI path, an arbitrary HTTP verb — lets an outsider mint a
//! new time series per request and push the process out of memory, so the HTTP
//! layer maps anything unrecognised onto [`ROUTE_UNMATCHED`] / [`METHOD_OTHER`]
//! before it reaches this module.
//!
//! What is here is what the skeleton can honestly measure. The channel metrics
//! named in ADR-0066 §8 (live connections, lease age, job latency, job errors)
//! arrive with the device channel in T-7 and belong on this same registry.

use std::time::Duration;

use prometheus::{HistogramOpts, HistogramVec, IntCounterVec, IntGaugeVec, Opts, Registry};

/// Prefix shared by every metric of this service.
pub const METRIC_PREFIX: &str = "agentos_edge_";

/// `route` label for a request that matched no route (a 404). Without this the
/// label would be the caller-chosen path.
pub const ROUTE_UNMATCHED: &str = "unmatched";
/// `method` label for a verb outside the standard set.
pub const METHOD_OTHER: &str = "other";

/// Content type of the Prometheus text exposition format.
pub const TEXT_CONTENT_TYPE: &str = prometheus::TEXT_FORMAT;

/// The service's metric registry plus the handles used to update it.
#[derive(Debug)]
pub struct Metrics {
    registry: Registry,
    http_requests_total: IntCounterVec,
    http_request_duration_seconds: HistogramVec,
}

impl Metrics {
    /// Builds the registry. Fails loudly if a metric name or label set is
    /// invalid, or if one is registered twice — both are programming errors
    /// that must surface at startup rather than as a silently missing series.
    pub fn new(version: &str) -> prometheus::Result<Self> {
        let registry = Registry::new();

        // Always 1. The point is the label: which build is answering.
        let build_info = IntGaugeVec::new(
            Opts::new(
                "agentos_edge_build_info",
                "Always 1; the version label identifies the running build.",
            ),
            &["version"],
        )?;
        build_info.with_label_values(&[version]).set(1);
        registry.register(Box::new(build_info))?;

        let http_requests_total = IntCounterVec::new(
            Opts::new(
                "agentos_edge_http_requests_total",
                "HTTP requests handled, by matched route, method and status code.",
            ),
            &["route", "method", "status"],
        )?;
        registry.register(Box::new(http_requests_total.clone()))?;

        let http_request_duration_seconds = HistogramVec::new(
            HistogramOpts::new(
                "agentos_edge_http_request_duration_seconds",
                "Time to produce a response, by matched route.",
            ),
            &["route"],
        )?;
        registry.register(Box::new(http_request_duration_seconds.clone()))?;

        Ok(Self {
            registry,
            http_requests_total,
            http_request_duration_seconds,
        })
    }

    /// Records one finished request. `route`, `method` and `status` must come
    /// from a bounded set — see the module note on cardinality.
    pub fn observe_request(&self, route: &str, method: &str, status: &str, elapsed: Duration) {
        self.http_requests_total
            .with_label_values(&[route, method, status])
            .inc();
        self.http_request_duration_seconds
            .with_label_values(&[route])
            .observe(elapsed.as_secs_f64());
    }

    /// Renders the registry in the Prometheus text format.
    pub fn encode(&self) -> prometheus::Result<String> {
        let mut body = String::new();
        prometheus::TextEncoder::new().encode_utf8(&self.registry.gather(), &mut body)?;
        Ok(body)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn build_info_carries_the_version_before_any_request() {
        let metrics = Metrics::new("9.9.9").expect("registry must build");

        let body = metrics.encode().expect("registry must encode");

        assert!(
            body.contains("agentos_edge_build_info{version=\"9.9.9\"} 1"),
            "{body}"
        );
    }

    #[test]
    fn an_observed_request_appears_as_a_counter_and_a_histogram() {
        let metrics = Metrics::new("0.0.0").expect("registry must build");

        metrics.observe_request("/healthz", "GET", "200", Duration::from_millis(3));

        let body = metrics.encode().expect("registry must encode");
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

    /// Guards the naming rule itself: a future metric added without the prefix
    /// would make this red.
    #[test]
    fn every_exported_series_uses_the_agentos_edge_prefix() {
        let metrics = Metrics::new("0.0.0").expect("registry must build");
        metrics.observe_request(ROUTE_UNMATCHED, METHOD_OTHER, "404", Duration::ZERO);

        let body = metrics.encode().expect("registry must encode");

        let names: Vec<&str> = body
            .lines()
            .filter_map(|line| line.strip_prefix("# TYPE "))
            .filter_map(|line| line.split_whitespace().next())
            .collect();
        assert!(!names.is_empty(), "no metrics were exported: {body}");
        for name in names {
            assert!(
                name.starts_with(METRIC_PREFIX),
                "`{name}` does not start with `{METRIC_PREFIX}`"
            );
        }
    }
}
