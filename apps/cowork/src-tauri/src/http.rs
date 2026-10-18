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
//! * **A self-signed certificate is accepted only by a client built for the kind
//!   sandbox** — `agentos.test` and the two other names that one ingress answers
//!   to. `reqwest` applies that flag per *client*, not per host, so the guard is
//!   the closed list in [`SELF_SIGNED_HOSTS`]: every name on it is under `.test`
//!   / `.localhost`, which RFC 6761 reserves and no real deployment can use. A
//!   staging/prod build therefore cannot inherit the sandbox's laxity.
//!
//! There is deliberately no `get(url)`-style escape hatch: adding one would make
//! the two guards above advisory.
//!
//! [`apply_host_policy`] is the single place both exceptions live, and the
//! updater reuses it ([`crate::updater`]) rather than building a second client
//! policy of its own.

use std::fmt;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::time::{Duration, Instant};

use url::Url;

/// Core ingress of the kind sandbox (README: `https://agentos.test:8443`). The
/// ingress strips `/api`, so paths passed here are relative to that prefix.
pub const DEFAULT_CORE_BASE_URL: &str = "https://agentos.test:8443/api";

/// Env var that points the host at another core (staging, prod).
pub const CORE_BASE_URL_ENV: &str = "AGENTOS_COWORK_CORE_BASE_URL";

/// Hostnames whose self-signed certificate the host accepts. Exactly three: the
/// kind ingress, under the three names that ingress answers to. Keep this list
/// closed — it is the only TLS exception.
// `agentos.localhost` is where the realm is published to the SYSTEM BROWSER
// (`*.localhost` needs no /etc/hosts line, RFC 6761); the host's own token
// exchange goes there too, so it shares the sandbox exceptions.
// `s3.agentos.test` is the SAME ingress in front of the sandbox object store: a
// machine step uploads its result to a presigned URL the server mints from
// `AGENTOS_S3_EXTERNAL_URL`, so without this name the sandbox's own upload hop
// cannot be exercised at all (no DNS entry, self-signed chain). `.test` is
// reserved by RFC 6761 and can never be a real deployment, and the match is
// exact, so this widens nothing outside the sandbox.
const SELF_SIGNED_HOSTS: &[&str] = &["agentos.test", "agentos.localhost", "s3.agentos.test"];

/// Where the kind ingress actually listens (README: the v3 cluster maps
/// 8080/8443 on the loopback so it can coexist with v2 on 80/443).
///
/// The port is carried by the URL, not by this address — `reqwest`'s `resolve`
/// ignores the port of the override because DNS has no notion of one — but it is
/// written here so the constant documents the full coordinate.
const SANDBOX_INGRESS: SocketAddr = SocketAddr::new(IpAddr::V4(Ipv4Addr::LOCALHOST), 8443);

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

/// `true` when the host accepts a self-signed certificate for `host`.
///
/// Exact match only: `evil-agentos.test` and `agentos.test.attacker.tld` are not
/// the sandbox, and a suffix check would have accepted both.
pub fn accepts_self_signed(host: &str) -> bool {
    SELF_SIGNED_HOSTS.contains(&host)
}

/// `true` when a connection to `host` provably terminates on this machine.
///
/// Either a loopback literal, or a name this host itself pins to the loopback
/// ([`sandbox_address`]) — which is the same thing by construction, since the
/// pin is what resolves it. The one definition behind the "plain http is only
/// allowed to this machine" rule, used by [`CoreClient::put_bytes`] and by
/// `jobs::upload_target`; two copies of it drifted once already (the sandbox
/// mints `http://s3.agentos.test:8080` as the presigned host, which the literal
/// check refused while the DNS pin was saying the opposite).
pub fn is_loopback_target(host: &str) -> bool {
    matches!(host, "127.0.0.1" | "localhost" | "[::1]" | "::1") || sandbox_address(host).is_some()
}

/// The loopback address `host` must be dialled at, or `None` for a real host.
///
/// Why pin DNS at all: the kind bootstrap deliberately needs no `sudo`, so
/// `/etc/hosts` has no `agentos.test` entry (README says to add one by hand only
/// if you want a *browser* to reach it) — verified on this machine: the name
/// does not resolve. Without a pin every call from an installed `.app` would
/// fail with a DNS error that looks like the core being down. This is exactly
/// what the repo's own `curl --resolve agentos.test:8443:127.0.0.1` does, and
/// what `vite.config.ts` does for the browser bundle.
pub fn sandbox_address(host: &str) -> Option<SocketAddr> {
    accepts_self_signed(host).then_some(SANDBOX_INGRESS)
}

/// Names a client built for `host` must resolve itself, all pointing at
/// [`SANDBOX_INGRESS`].
///
/// Every sandbox name, not just the requested one — the core ingress and the
/// object store are the same ingress under two names, and a presigned PUT goes
/// to the second one on the client built for the first. Empty for a real host:
/// a pin there would send production traffic to whatever listens on a
/// developer's loopback.
pub fn sandbox_pins(host: &str) -> &'static [&'static str] {
    if accepts_self_signed(host) {
        SELF_SIGNED_HOSTS
    } else {
        &[]
    }
}

/// Applies the sandbox exceptions — and nothing else — to a client builder.
///
/// What the scope actually is, stated precisely because it is a security claim:
///
/// * **The TLS exception is client-wide, not per-host.**
///   `danger_accept_invalid_certs` is a property of the `reqwest::Client`, so a
///   client built for a sandbox host accepts an unverified chain for *every*
///   host it later dials (which is why [`CoreClient::put_bytes`] can reach the
///   sandbox object store at all). What keeps that safe is the list, not the
///   call: every name in [`SELF_SIGNED_HOSTS`] is under `.test` / `.localhost`,
///   reserved by RFC 6761 and therefore never a real deployment — pinned by
///   `the_self_signed_list_can_only_ever_name_the_sandbox`. A client built for
///   a real host gets a fully verified chain, which is the case that matters.
/// * **The DNS pin is per-host**, so it is registered for every name in
///   [`sandbox_pins`] — but only when the host this client is for is itself a
///   sandbox name. The core ingress and the object store are the same ingress
///   under two names, and a presigned PUT goes to the second one on a client
///   built for the first; registering only the requested name left
///   `s3.agentos.test` unresolvable (there is no `/etc/hosts` entry) and the
///   upload hop could not be exercised at all. A real host gets no pin
///   whatsoever: a pin there would send production traffic to whatever listens
///   on a developer's loopback.
pub fn apply_host_policy(builder: reqwest::ClientBuilder, host: &str) -> reqwest::ClientBuilder {
    let pins = sandbox_pins(host);
    if pins.is_empty() {
        return builder;
    }
    let mut builder = builder.danger_accept_invalid_certs(true);
    for name in pins {
        builder = builder.resolve(name, SANDBOX_INGRESS);
    }
    builder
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

    /// Reads [`CORE_BASE_URL_ENV`], falling back to the kind ingress.
    pub fn from_env() -> Result<Self, HttpError> {
        // Host process config, read once at startup; the webview never reaches it.
        let raw = std::env::var(CORE_BASE_URL_ENV).unwrap_or_else(|_| DEFAULT_CORE_BASE_URL.into());
        Self::new(&raw)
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
    // The sandbox ingress serves a self-signed certificate and is not in DNS.
    // Both exceptions live in apply_host_policy, scoped to SELF_SIGNED_HOSTS.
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
                        // Reason phrase only: a body could echo back data the
                        // webview is not allowed to see.
                        detail: status.canonical_reason().unwrap_or("error").to_string(),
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
        if let Some(len) = response.content_length() {
            if len as usize > MAX_RESPONSE_BYTES {
                return Err(HttpError::TooLarge(len as usize));
            }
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

    #[test]
    fn the_self_signed_list_can_only_ever_name_the_sandbox() {
        // The TLS exception is a property of the CLIENT, not of one host: a
        // client built for `agentos.test` accepts an unverified chain for
        // whatever it dials. So the guard is this list, and the invariant that
        // makes it safe is that every name on it is under a suffix RFC 6761
        // reserves for local use and no public CA or deployment can hold.
        // RED the moment a routable name (`staging.frt.vn`) is added.
        for host in SELF_SIGNED_HOSTS {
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

    #[test]
    fn a_sandbox_client_resolves_every_sandbox_name_not_just_its_own() {
        // A presigned PUT goes to `s3.agentos.test` on the client built for the
        // core host `agentos.test` — the same ingress under a second name. With
        // only the requested name registered, that upload failed with a DNS
        // error (there is no /etc/hosts entry; the bootstrap takes no sudo).
        // RED when `sandbox_pins` narrows back to the host it was asked about.
        assert_eq!(sandbox_pins("agentos.test"), SELF_SIGNED_HOSTS);
        assert!(sandbox_pins("agentos.test").contains(&"s3.agentos.test"));
        assert_eq!(sandbox_pins("s3.agentos.test"), SELF_SIGNED_HOSTS);
        // A real deployment keeps ordinary DNS, which is the case that matters.
        for real in ["cowork.fptshop.com.vn", "evil-agentos.test", "localhost"] {
            assert!(sandbox_pins(real).is_empty(), "{real} must not be pinned");
        }
        apply_host_policy(reqwest::Client::builder(), "agentos.test")
            .build()
            .expect("a sandbox client must build with every sandbox name pinned");
    }

    #[test]
    fn dns_is_pinned_to_the_loopback_for_the_sandbox_host_only() {
        // /etc/hosts has no agentos.test entry on a machine bootstrapped without
        // sudo, so without this pin an installed .app cannot reach the core at
        // all. Scoped by the same list as the TLS exception.
        let pinned = sandbox_address("agentos.test").expect("the sandbox host must be pinned");
        assert_eq!(pinned.ip().to_string(), "127.0.0.1");
        assert_eq!(pinned.port(), 8443);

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
