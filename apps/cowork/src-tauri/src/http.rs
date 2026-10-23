//! The host's ONE outbound door to the AgentOS core.
//!
//! Every call the webview asks for goes through here, which is what keeps three
//! properties true in a single reviewable place:
//!
//! * **The bearer never leaves the host.** [`CoreClient::send`] attaches it; the
//!   webview only ever receives parsed results (ADR-0059 §5, plan §2.9).
//! * **The webview cannot choose a destination.** It passes *ids*, never URLs,
//!   and [`safe_id`] rejects anything that is not an opaque id — so a script
//!   injected into the webview cannot aim a bearer-carrying client at its own
//!   host. Same reason [`safe_header_value`] exists: `Idempotency-Key` comes
//!   from the webview and a CR/LF in it would be header injection.
//! * **A self-signed certificate is accepted only by a sandbox build.** The
//!   exception, the DNS pin and the env override exist only under
//!   `cfg(cowork_sandbox)`, which `build.rs` sets for the `local` release
//!   channel alone; a ci/uat/prod binary does not contain them at all. Even
//!   there the list is closed ([`crate::release_channel::SANDBOX_HOSTS`], names
//!   under `.test` / `.localhost` only — RFC 6761, validated at build time).
//!
//! There is deliberately no `get(url)`-style escape hatch: adding one would make
//! the two guards above advisory.
//!
//! [`apply_host_policy`] is the single place both exceptions — and the system
//! proxy ([`crate::proxy`], R-9) — live; the updater reuses it
//! ([`crate::updater`]) rather than building a second client policy of its own.

use std::fmt;
#[cfg(cowork_sandbox)]
use std::net::SocketAddr;
use std::time::{Duration, Instant};

use url::Url;

use crate::release_channel;

/// Env var that points a SANDBOX build at another core. Absent from every
/// other build: there, the release channel is the only source of the core URL.
#[cfg(cowork_sandbox)]
pub const CORE_BASE_URL_ENV: &str = "AGENTOS_COWORK_CORE_BASE_URL";

/// Bodies larger than this are refused instead of buffered.
const MAX_RESPONSE_BYTES: usize = 4 * 1024 * 1024;

/// Ceiling on one presigned upload. A machine step produces a report or an
/// export, not a disk image; refusing is better than a 20-minute PUT.
pub const MAX_UPLOAD_BYTES: usize = 64 * 1024 * 1024;

/// An upload may legitimately take much longer than an API call.
const UPLOAD_TIMEOUT: Duration = Duration::from_secs(300);

/// Opaque ids (run, approval, conversation, turn) may not be longer.
pub const MAX_ID_LEN: usize = 128;

const REQUEST_TIMEOUT: Duration = Duration::from_secs(30);
/// Streams (chat, run events) stay open far longer than a request, so only the
/// connect phase is bounded for them.
const CONNECT_TIMEOUT: Duration = Duration::from_secs(10);

/// Failures of the outbound door. Serialized to the webview as a stable
/// `code:detail` string — never with a response body that could carry a token.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum HttpError {
    #[error("config:{0}")]
    Config(String),
    /// The caller passed something that is not an opaque id / safe header value.
    #[error("invalid_input:{0}")]
    InvalidInput(String),
    /// A destination that is not https (and not loopback) — refused before any
    /// bearer is attached.
    #[error("insecure_transport:{0}")]
    Insecure(String),
    #[error("transport:{0}")]
    Transport(String),
    /// Non-2xx. `detail` is a short, body-free summary.
    #[error("status_{status}:{detail}")]
    Status { status: u16, detail: String },
    #[error("response_too_large:{0}")]
    TooLarge(usize),
}

impl serde::Serialize for HttpError {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_string())
    }
}

impl HttpError {
    /// Machine-readable prefix, for the webview to branch on.
    pub fn code(&self) -> &'static str {
        match self {
            Self::Config(_) => "config",
            Self::InvalidInput(_) => "invalid_input",
            Self::Insecure(_) => "insecure_transport",
            Self::Transport(_) => "transport",
            Self::Status { .. } => "status",
            Self::TooLarge(_) => "response_too_large",
        }
    }

    /// HTTP status, when the failure was a response rather than a transport error.
    pub fn status(&self) -> Option<u16> {
        match self {
            Self::Status { status, .. } => Some(*status),
            _ => None,
        }
    }
}

/// Where the sandbox ingress listens (`COWORK_SANDBOX_INGRESS` at build time,
/// default the loopback). `reqwest`'s `resolve` ignores the port — the URL
/// carries it — but the constant documents the full coordinate.
#[cfg(cowork_sandbox)]
fn sandbox_ingress() -> SocketAddr {
    release_channel::SANDBOX_INGRESS
        .parse()
        .expect("build.rs validated SANDBOX_INGRESS as IPv4:port")
}

/// `true` when the host accepts a self-signed certificate for `host`.
///
/// Exact match only: `evil-agentos.test` and `agentos.test.attacker.tld` are not
/// the sandbox, and a suffix check would have accepted both. Always `false`
/// outside a sandbox build.
pub fn accepts_self_signed(host: &str) -> bool {
    sandbox_pins(host).contains(&host)
}

/// `true` when a connection to `host` provably terminates on this machine (or,
/// for a sandbox build with a LAN ingress, on the sandbox the build was made
/// for): a loopback literal, or a name this host pins itself
/// ([`sandbox_address`]). The one definition behind "plain http only to this
/// machine", used by [`CoreClient::put_bytes`] and `jobs::upload_target`.
pub fn is_loopback_target(host: &str) -> bool {
    matches!(host, "127.0.0.1" | "localhost" | "[::1]" | "::1") || sandbox_address(host).is_some()
}

/// The ingress address `host` must be dialled at, or `None` for a real host.
///
/// Why pin DNS at all: the kind bootstrap needs no `sudo`, so the sandbox names
/// are usually not in `/etc/hosts` (TD-0469); without the pin every call from an
/// installed app would fail with a DNS error that looks like the core being
/// down — the repo's own `curl --resolve` does the same.
#[cfg(cowork_sandbox)]
pub fn sandbox_address(host: &str) -> Option<std::net::SocketAddr> {
    accepts_self_signed(host).then(sandbox_ingress)
}

#[cfg(not(cowork_sandbox))]
pub fn sandbox_address(_host: &str) -> Option<std::net::SocketAddr> {
    None
}

/// Names a client built for `host` must resolve itself, all at the ingress.
///
/// Every sandbox name, not just the requested one — the core ingress and the
/// object store are the same ingress under two names, and a presigned PUT goes
/// to the second one on the client built for the first. Empty for a real host
/// (a pin there would send production traffic to a developer's loopback) and
/// always empty outside a sandbox build.
#[cfg(cowork_sandbox)]
pub fn sandbox_pins(host: &str) -> &'static [&'static str] {
    if release_channel::SANDBOX_HOSTS.contains(&host) {
        release_channel::SANDBOX_HOSTS
    } else {
        &[]
    }
}

#[cfg(not(cowork_sandbox))]
pub fn sandbox_pins(_host: &str) -> &'static [&'static str] {
    &[]
}

/// Applies the system proxy ([`crate::proxy`]) and the sandbox exceptions — nothing else.
///
/// * **The TLS exception is client-wide, not per-host**
///   (`danger_accept_invalid_certs` is a property of the `reqwest::Client`). What
///   keeps that safe is that it only exists in a sandbox build, and there only
///   for a client built for a sandbox name — every one of them reserved by
///   RFC 6761 (`build.rs` refuses anything else).
/// * **The DNS pin is per-host**, registered for every name in [`sandbox_pins`]
///   when the host this client is for is itself a sandbox name.
///
/// Outside a sandbox build only the proxy applies: a ci/uat/prod binary cannot
/// turn certificate verification off, because the call is not compiled in.
#[cfg(cowork_sandbox)]
pub fn apply_host_policy(builder: reqwest::ClientBuilder, host: &str) -> reqwest::ClientBuilder {
    let mut builder = builder.proxy(crate::proxy::host_proxy());
    let pins = sandbox_pins(host);
    if !pins.is_empty() {
        builder = builder.danger_accept_invalid_certs(true);
    }
    for name in pins {
        builder = builder.resolve(name, sandbox_ingress());
    }
    builder
}

#[cfg(not(cowork_sandbox))]
pub fn apply_host_policy(builder: reqwest::ClientBuilder, _host: &str) -> reqwest::ClientBuilder {
    builder.proxy(crate::proxy::host_proxy())
}

/// Validates an opaque id that is about to become a URL path segment.
///
/// Rejects everything that could change the *shape* of the request: `/` (new
/// segment), `..` (traversal), `%` (double-encoding), whitespace and control
/// bytes. `:` is allowed because ids like `sha256:…` are passed around, but it
/// cannot start the value (that would read as a scheme).
pub fn safe_id(kind: &'static str, value: &str) -> Result<String, HttpError> {
    if value.is_empty() {
        return Err(HttpError::InvalidInput(format!("{kind}_empty")));
    }
    if value.len() > MAX_ID_LEN {
        return Err(HttpError::InvalidInput(format!("{kind}_too_long")));
    }
    if value.starts_with(':') || value.contains("..") {
        return Err(HttpError::InvalidInput(format!("{kind}_shape")));
    }
    let ok = value
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.' | b':'));
    if !ok {
        return Err(HttpError::InvalidInput(format!("{kind}_charset")));
    }
    Ok(value.to_string())
}

/// Validates a header value supplied by the webview (`Idempotency-Key`).
///
/// A CR or LF here would let the webview append headers of its own, so the
/// charset is restricted to visible ASCII and the length is capped.
pub fn safe_header_value(kind: &'static str, value: &str) -> Result<String, HttpError> {
    if value.is_empty() || value.len() > MAX_ID_LEN {
        return Err(HttpError::InvalidInput(format!("{kind}_length")));
    }
    if !value.bytes().all(|b| (0x21..=0x7e).contains(&b)) {
        return Err(HttpError::InvalidInput(format!("{kind}_charset")));
    }
    Ok(value.to_string())
}

/// Where the core lives, and nothing else. Read once at startup.
#[derive(Clone, PartialEq, Eq)]
pub struct HostConfig {
    base: Url,
}

impl fmt::Debug for HostConfig {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("HostConfig")
            .field("base", &self.base.as_str())
            .finish()
    }
}

impl HostConfig {
    /// Parses and *validates* a base URL: https, or http on loopback for a local
    /// dev core. Anything else is refused here rather than at the first request.
    pub fn new(base_url: &str) -> Result<Self, HttpError> {
        let base = Url::parse(base_url).map_err(|e| HttpError::Config(format!("base_url:{e}")))?;
        let host = base
            .host_str()
            .ok_or_else(|| HttpError::Config("base_url_no_host".into()))?
            .to_string();
        let loopback = matches!(host.as_str(), "127.0.0.1" | "localhost" | "[::1]");
        match base.scheme() {
            "https" => {}
            "http" if loopback => {}
            scheme => {
                return Err(HttpError::Insecure(format!("{scheme}://{host}")));
            }
        }
        Ok(Self { base })
    }

    /// The core of this build's release channel. A sandbox build alone may be
    /// pointed elsewhere with `CORE_BASE_URL_ENV`; no other build reads the env.
    pub fn from_env() -> Result<Self, HttpError> {
        #[cfg(cowork_sandbox)]
        if let Ok(raw) = std::env::var(CORE_BASE_URL_ENV) {
            return Self::new(&raw);
        }
        Self::new(release_channel::CORE_BASE_URL)
    }

    pub fn host(&self) -> &str {
        self.base.host_str().unwrap_or_default()
    }

    pub fn base_url(&self) -> &str {
        self.base.as_str()
    }

    /// Builds `<base>/<segments…>`, percent-encoding each segment.
    ///
    /// Segments are joined by this function, never by the caller, so a caller
    /// cannot smuggle a second path segment or a different host into the URL.
    pub fn endpoint(&self, segments: &[&str]) -> Result<Url, HttpError> {
        let mut url = self.base.clone();
        {
            let mut path = url
                .path_segments_mut()
                .map_err(|_| HttpError::Config("base_url_cannot_be_a_base".into()))?;
            // A base of `…/api/` would otherwise produce `…/api//chat`.
            path.pop_if_empty();
            for segment in segments {
                if segment.is_empty() || segment.contains('/') {
                    return Err(HttpError::InvalidInput(format!("segment:{segment}")));
                }
                path.push(segment);
            }
        }
        Ok(url)
    }
}

/// The host's HTTP client: one `reqwest::Client`, one TLS posture, one place
/// where the bearer is attached.
pub struct CoreClient {
    config: HostConfig,
    inner: reqwest::Client,
}

impl fmt::Debug for CoreClient {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("CoreClient")
            .field("config", &self.config)
            .finish_non_exhaustive()
    }
}

/// Builds the one kind of `reqwest::Client` this host uses.
///
/// Both the core client and the OIDC token exchange go through here, so the TLS
/// posture, the client identification header and the connect timeout are decided
/// a second `Client::builder()` elsewhere would be a second security policy.
pub fn build_client(host: &str) -> Result<reqwest::Client, HttpError> {
    let builder = reqwest::Client::builder()
        .connect_timeout(CONNECT_TIMEOUT)
        .user_agent(concat!("rai-cowork/", env!("CARGO_PKG_VERSION")));
    // Sandbox-only exceptions (self-signed ingress, DNS pin) live in
    // apply_host_policy and are not compiled into a non-local build.
    apply_host_policy(builder, host)
        .build()
        .map_err(|e| HttpError::Transport(e.to_string()))
}

impl CoreClient {
    pub fn new(config: HostConfig) -> Result<Self, HttpError> {
        let inner = build_client(config.host())?;
        Ok(Self { config, inner })
    }

    pub fn config(&self) -> &HostConfig {
        &self.config
    }

    /// The host's one `reqwest::Client`.
    ///
    /// Exposed for exactly one caller: the device channel upgrades a request on
    /// this client into a WebSocket (`edge.rs`). Going through the same client
    /// is the point — the WSS connection then inherits
    /// [`apply_host_policy`]'s TLS posture and DNS pin instead of a second,
    /// separately-configured security policy.
    pub fn shared(&self) -> &reqwest::Client {
        &self.inner
    }

    /// Starts a request with the bearer attached. `extra_headers` carries
    /// already-validated values (see [`safe_header_value`]).
    pub fn request(
        &self,
        method: reqwest::Method,
        segments: &[&str],
        bearer: &str,
        extra_headers: &[(&'static str, String)],
    ) -> Result<reqwest::RequestBuilder, HttpError> {
        let url = self.config.endpoint(segments)?;
        let mut builder = self
            .inner
            .request(method, url)
            .bearer_auth(bearer)
            .timeout(REQUEST_TIMEOUT);
        for (name, value) in extra_headers {
            builder = builder.header(*name, value.as_str());
        }
        Ok(builder)
    }

    /// Like [`Self::request`] but without the per-request timeout, for streams
    /// that stay open (chat relay, run events).
    pub fn stream_request(
        &self,
        method: reqwest::Method,
        segments: &[&str],
        bearer: &str,
        extra_headers: &[(&'static str, String)],
    ) -> Result<reqwest::RequestBuilder, HttpError> {
        let url = self.config.endpoint(segments)?;
        let mut builder = self
            .inner
            .request(method, url)
            .bearer_auth(bearer)
            .header("Accept", "text/event-stream");
        for (name, value) in extra_headers {
            builder = builder.header(*name, value.as_str());
        }
        Ok(builder)
    }

    /// Sends a prepared request and returns the response, failing loud on non-2xx.
    ///
    /// `label` names the call for the observability line below; it must not
    /// contain user data.
    pub async fn send(
        &self,
        label: &str,
        builder: reqwest::RequestBuilder,
    ) -> Result<reqwest::Response, HttpError> {
        let started = Instant::now();
        let outcome = builder.send().await;
        let elapsed_ms = started.elapsed().as_millis();
        match outcome {
            Ok(response) => {
                let status = response.status();
                observe(label, status.as_u16(), elapsed_ms);
                if status.is_success() {
                    Ok(response)
                } else {
                    Err(HttpError::Status {
                        status: status.as_u16(),
                        detail: api_error_code(&response.bytes().await.unwrap_or_default())
                            .unwrap_or_else(|| status.canonical_reason().unwrap_or("error").into()),
                    })
                }
            }
            Err(err) => {
                observe(label, 0, elapsed_ms);
                Err(HttpError::Transport(transport_detail(&err)))
            }
        }
    }

    /// Reads a JSON body with a hard size cap.
    pub async fn json(
        &self,
        label: &str,
        builder: reqwest::RequestBuilder,
    ) -> Result<serde_json::Value, HttpError> {
        let response = self.send(label, builder).await?;
        if let Some(len) = response.content_length()
            && len as usize > MAX_RESPONSE_BYTES
        {
            return Err(HttpError::TooLarge(len as usize));
        }
        let bytes = response
            .bytes()
            .await
            .map_err(|e| HttpError::Transport(transport_detail(&e)))?;
        if bytes.len() > MAX_RESPONSE_BYTES {
            return Err(HttpError::TooLarge(bytes.len()));
        }
        serde_json::from_slice(&bytes).map_err(|e| HttpError::Transport(format!("json:{e}")))
    }

    /// Uploads bytes to an **absolute** URL with no credential attached.
    ///
    /// The one place this host sends a request somewhere it did not build the
    /// path for, and the exception is narrow by construction:
    ///
    /// * It is used only for a **presigned** object-store PUT, where the URL
    ///   *is* the capability — so attaching the bearer would hand the user's
    ///   session to the object store for no reason. Nothing is attached.
    /// * The caller must have validated that the URL is a presigned target
    ///   (`jobs::upload_target`); this method additionally refuses anything
    ///   that is not https, or http on the loopback.
    /// * A separate client is NOT built: the host's one `reqwest::Client` is
    ///   reused, so the TLS posture and the sandbox DNS pin still apply.
    ///
    /// It is deliberately not reachable from the webview: the only caller is the
    /// job runner, with a URL that arrived inside a server-dispatched job.
    pub async fn put_bytes(
        &self,
        label: &str,
        url: &Url,
        body: Vec<u8>,
        content_type: &str,
    ) -> Result<(), HttpError> {
        let host = url
            .host_str()
            .ok_or_else(|| HttpError::InvalidInput("upload_url_no_host".into()))?;
        match url.scheme() {
            "https" => {}
            // Plain http only where the connection provably ends on this
            // machine: a loopback literal, or a name this host pins to the
            // loopback itself ([`is_loopback_target`]). The kind sandbox mints
            // `http://s3.agentos.test:8080` as the presigned host, which is the
            // same ingress on the same loopback.
            "http" if is_loopback_target(host) => {}
            scheme => return Err(HttpError::Insecure(format!("{scheme}://{host}"))),
        }
        if body.len() > MAX_UPLOAD_BYTES {
            return Err(HttpError::TooLarge(body.len()));
        }
        let request = self
            .inner
            .put(url.clone())
            .header("Content-Type", content_type)
            .timeout(UPLOAD_TIMEOUT)
            .body(body);
        self.send(label, request).await.map(|_| ())
    }
}

/// Non-2xx detail: the API's code-shaped ([`safe_id`]) problem `code` or legacy
/// `detail` — never prose or any other part of the body (else: reason phrase).
fn api_error_code(body: &[u8]) -> Option<String> {
    let v: serde_json::Value = serde_json::from_slice(body).ok()?;
    let code = v.get("code").or_else(|| v.get("detail"))?.as_str()?;
    safe_id("api_error_code", code).ok()
}

/// Short, token-free description of a transport failure.
///
/// `reqwest::Error::to_string()` includes the URL, which for this host is fine
/// (no credentials in the URL) but can be long; the kind is what a user needs.
fn transport_detail(err: &reqwest::Error) -> String {
    if err.is_timeout() {
        "timeout".into()
    } else if err.is_connect() {
        "connect".into()
    } else if err.is_decode() {
        "decode".into()
    } else if err.is_body() {
        "body".into()
    } else {
        "request".into()
    }
}

/// One structured line per outbound call: latency + status, no payload.
///
/// A desktop host has no `/metrics` endpoint to scrape, so the rule "every
/// external call has a latency measure and a visible error" (rules §6.7) is met
/// by a line the support bundle can grep. `status = 0` means the call never got
/// a response.
fn observe(label: &str, status: u16, elapsed_ms: u128) {
    eprintln!("agentos_cowork_http call={label} status={status} ms={elapsed_ms}");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(cowork_sandbox)]
    #[test]
    fn self_signed_is_accepted_for_the_sandbox_host_only() {
        assert!(accepts_self_signed("agentos.test"));
        assert!(accepts_self_signed("agentos.localhost"));
        // The sandbox object store: a machine step PUTs its result to a
        // presigned URL on this name, so it shares the ingress's exceptions.
        assert!(accepts_self_signed("s3.agentos.test"));
        assert!(!accepts_self_signed("s3.agentos.test.attacker.tld"));
        assert!(!accepts_self_signed("evil.agentos.localhost"));
        // Near-misses that a `ends_with` / `contains` check would have let in.
        assert!(!accepts_self_signed("evil-agentos.test"));
        assert!(!accepts_self_signed("agentos.test.attacker.tld"));
        assert!(!accepts_self_signed("agentops.test"));
        assert!(!accepts_self_signed("localhost"));
    }

    #[cfg(cowork_sandbox)]
    #[test]
    fn the_self_signed_list_can_only_ever_name_the_sandbox() {
        // The TLS exception is a property of the CLIENT, not of one host: a
        // client built for `agentos.test` accepts an unverified chain for
        // whatever it dials. So the guard is this list, and the invariant that
        // makes it safe is that every name on it is under a suffix RFC 6761
        // reserves for local use and no public CA or deployment can hold.
        // RED the moment a routable name (`staging.frt.vn`) is added.
        for host in release_channel::SANDBOX_HOSTS {
            assert!(
                host.ends_with(".test") || host.ends_with(".localhost"),
                "{host} is routable — a client built for it would accept any \
                 certificate from anywhere"
            );
            assert!(
                !host.contains('*'),
                "{host}: no wildcards, the match is exact"
            );
        }
    }

    #[cfg(cowork_sandbox)]
    #[test]
    fn plain_http_is_allowed_only_where_the_connection_ends_on_this_machine() {
        for local in ["127.0.0.1", "localhost", "[::1]", "::1"] {
            assert!(is_loopback_target(local), "{local}");
        }
        // The sandbox names ARE the loopback: this host pins them there itself,
        // which is what resolves them at all. RED when the predicate goes back
        // to literals only — the sandbox mints `http://s3.agentos.test:8080` as
        // the presigned host, so every machine upload would be refused
        // `insecure_transport` before a byte left.
        assert!(is_loopback_target("s3.agentos.test"));
        assert!(is_loopback_target("agentos.test"));
        for remote in [
            "minio.example",
            "s3.amazonaws.com",
            "s3.agentos.test.attacker.tld",
            "evil-agentos.test",
        ] {
            assert!(!is_loopback_target(remote), "{remote}");
        }
    }

    #[cfg(cowork_sandbox)]
    #[test]
    fn a_sandbox_client_resolves_every_sandbox_name_not_just_its_own() {
        // A presigned PUT goes to `s3.agentos.test` on the client built for the
        // core host `agentos.test` — the same ingress under a second name. With
        // only the requested name registered, that upload failed with a DNS
        // error (there is no /etc/hosts entry; the bootstrap takes no sudo).
        // RED when `sandbox_pins` narrows back to the host it was asked about.
        assert_eq!(sandbox_pins("agentos.test"), release_channel::SANDBOX_HOSTS);
        assert!(sandbox_pins("agentos.test").contains(&"s3.agentos.test"));
        assert_eq!(
            sandbox_pins("s3.agentos.test"),
            release_channel::SANDBOX_HOSTS
        );
        // A real deployment keeps ordinary DNS, which is the case that matters.
        for real in ["cowork.fptshop.com.vn", "evil-agentos.test", "localhost"] {
            assert!(sandbox_pins(real).is_empty(), "{real} must not be pinned");
        }
        apply_host_policy(reqwest::Client::builder(), "agentos.test")
            .build()
            .expect("a sandbox client must build with every sandbox name pinned");
    }

    #[cfg(cowork_sandbox)]
    #[test]
    fn dns_is_pinned_to_the_loopback_for_the_sandbox_host_only() {
        // /etc/hosts has no agentos.test entry on a machine bootstrapped without
        // sudo, so without this pin an installed .app cannot reach the core at
        // all. Scoped by the same list as the TLS exception.
        let pinned = sandbox_address("agentos.test").expect("the sandbox host must be pinned");
        // The build-time ingress (COWORK_SANDBOX_INGRESS, default 127.0.0.1:8443).
        assert_eq!(pinned.to_string(), release_channel::SANDBOX_INGRESS);

        // A real deployment must keep real DNS: a pin here would send production
        // traffic to whatever listens on the developer's loopback.
        for real in [
            "cowork.fptshop.com.vn",
            "evil-agentos.test",
            "agentos.test.attacker.tld",
            "localhost",
        ] {
            assert_eq!(sandbox_address(real), None, "{real} must not be pinned");
        }
    }

    #[test]
    fn the_two_sandbox_exceptions_travel_together() {
        // Both are decided by one function, so a client built for a real host can
        // never get one exception without the other. Asserted through the public
        // surface: a client that builds for each case, and the policy inputs.
        for host in ["agentos.test", "cowork.fptshop.com.vn"] {
            let expected_lax = accepts_self_signed(host);
            assert_eq!(
                sandbox_address(host).is_some(),
                expected_lax,
                "{host}: TLS laxity and the DNS pin must share one scope"
            );
            apply_host_policy(reqwest::Client::builder(), host)
                .build()
                .unwrap_or_else(|e| panic!("{host}: policy must produce a usable client: {e}"));
        }
    }

    #[cfg(not(cowork_sandbox))]
    #[test]
    fn a_non_sandbox_build_has_no_tls_or_dns_exception_at_all() {
        // R-4: a ci/uat/prod binary cannot be talked into trusting the sandbox,
        // whatever name it is handed.
        for host in ["agentos.test", "agentos.localhost", "s3.agentos.test"] {
            assert!(!accepts_self_signed(host), "{host}");
            assert_eq!(sandbox_address(host), None, "{host}");
            assert!(sandbox_pins(host).is_empty(), "{host}");
            assert!(!is_loopback_target(host), "{host}");
        }
    }

    #[test]
    fn the_default_core_is_the_release_channel_core() {
        assert_eq!(
            HostConfig::new(release_channel::CORE_BASE_URL)
                .expect("the channel core must be a valid base")
                .base_url(),
            release_channel::CORE_BASE_URL
        );
    }

    #[test]
    fn base_url_must_be_https_unless_loopback() {
        assert!(HostConfig::new("https://agentos.test:8443/api").is_ok());
        assert!(HostConfig::new("http://127.0.0.1:8080/api").is_ok());
        assert!(HostConfig::new("http://localhost:8080/api").is_ok());

        let err = HostConfig::new("http://core.example.com/api").expect_err("plain http refused");
        assert_eq!(err.code(), "insecure_transport");
    }

    #[test]
    fn endpoint_joins_segments_without_letting_a_caller_add_one() {
        let config = HostConfig::new("https://agentos.test:8443/api").unwrap();
        assert_eq!(
            config.endpoint(&["chat"]).unwrap().as_str(),
            "https://agentos.test:8443/api/chat"
        );
        assert_eq!(
            config
                .endpoint(&["runs", "run_123", "events"])
                .unwrap()
                .as_str(),
            "https://agentos.test:8443/api/runs/run_123/events"
        );
        // A segment carrying its own `/` is refused, so `approvals/{id}/decide`
        // cannot be rewritten into another endpoint by the id alone.
        let err = config.endpoint(&["approvals", "x/decide"]).unwrap_err();
        assert_eq!(err.code(), "invalid_input");
    }

    #[test]
    fn endpoint_percent_encodes_a_hostile_segment() {
        let config = HostConfig::new("https://agentos.test:8443/api").unwrap();
        // Even if validation were bypassed, the URL builder must not emit a
        // traversal: the segment is encoded, the host is untouched.
        let url = config.endpoint(&["approvals", "..%2Fadmin"]).unwrap();
        assert_eq!(url.host_str(), Some("agentos.test"));
        assert!(
            url.path().starts_with("/api/approvals/"),
            "path={}",
            url.path()
        );
    }

    #[test]
    fn trailing_slash_in_base_does_not_double_up() {
        let config = HostConfig::new("https://agentos.test:8443/api/").unwrap();
        assert_eq!(
            config.endpoint(&["approvals"]).unwrap().as_str(),
            "https://agentos.test:8443/api/approvals"
        );
    }

    #[test]
    fn safe_id_rejects_everything_that_changes_the_request_shape() {
        assert_eq!(safe_id("run_id", "run_8f21ac9b").unwrap(), "run_8f21ac9b");
        assert_eq!(safe_id("plan_hash", "sha256:7b9c").unwrap(), "sha256:7b9c");

        for hostile in [
            "",
            "../../admin",
            "run/../../admin",
            "run id",
            "run%2fid",
            "run\nX-Injected: 1",
            ":scheme",
            "run\u{0}id",
            &"a".repeat(MAX_ID_LEN + 1),
        ] {
            let err =
                safe_id("run_id", hostile).expect_err(&format!("{hostile:?} must be refused"));
            assert_eq!(err.code(), "invalid_input");
        }
    }

    #[test]
    fn safe_header_value_blocks_header_injection() {
        assert_eq!(
            safe_header_value("idempotency_key", "sha256-abc.123").unwrap(),
            "sha256-abc.123"
        );
        for hostile in ["", "key\r\nX-Role: admin", "key with space", "key\u{7f}"] {
            assert_eq!(
                safe_header_value("idempotency_key", hostile)
                    .unwrap_err()
                    .code(),
                "invalid_input",
                "{hostile:?} must be refused"
            );
        }
    }

    #[test]
    fn errors_serialize_as_a_stable_code_string() {
        let err = HttpError::Status {
            status: 409,
            detail: "Conflict".into(),
        };
        assert_eq!(err.status(), Some(409));
        assert_eq!(
            serde_json::to_string(&err).unwrap(),
            "\"status_409:Conflict\""
        );
    }

    #[test]
    fn status_detail_keeps_only_the_api_error_code() {
        assert_eq!(
            api_error_code(br#"{"detail":"device_unavailable"}"#).as_deref(),
            Some("device_unavailable")
        );
        assert_eq!(
            api_error_code(br#"{"code":"RUN_NOT_FOUND","detail":"run x gone"}"#).as_deref(),
            Some("RUN_NOT_FOUND")
        );
        for prose in [
            &br#"{"detail":"run not found"}"#[..],
            br#"{"detail":[{"msg":"x"}]}"#,
            b"<html>",
        ] {
            assert_eq!(
                api_error_code(prose),
                None,
                "{prose:?} must not reach the webview"
            );
        }
    }

    #[test]
    fn client_builds_against_the_sandbox() {
        let config = HostConfig::new("https://agentos.test:8443/api").unwrap();
        let client = CoreClient::new(config).expect("client builds");
        assert_eq!(client.config().host(), "agentos.test");
        // Debug must not grow a field that could print a token.
        assert_eq!(
            format!("{client:?}"),
            "CoreClient { config: HostConfig { base: \"https://agentos.test:8443/api\" }, .. }"
        );
    }
}
