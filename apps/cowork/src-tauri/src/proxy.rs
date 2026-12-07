//! Which proxy a host call goes through (spec `cowork-windows` R-9, §Design 7).
//!
//! Every client this host builds gets the ONE [`reqwest::Proxy`] made here,
//! through `http::apply_host_policy` — the only place clients are built (core,
//! OIDC token endpoint, device WebSocket, presigned PUT, update check). Per target URL
//! it decides, in this order:
//!
//! 1. **A sandbox host is always DIRECT** (`cfg(cowork_sandbox)` only): the
//!    sandbox ingress is pinned to this machine/LAN, a company proxy cannot
//!    reach it.
//! 2. **PAC / WPAD** — a [`ProxySource`]. On Windows that is WinHTTP evaluating
//!    the user's auto-config script or auto-detect ([`windows`]), cached per
//!    origin for [`CACHE_TTL`]. Elsewhere there is no PAC source yet (macOS PAC is
//!    unverified, spec OQ-11) and the source always answers
//!    [`Decision::Unknown`].
//! 3. **Static system proxy** — on [`Decision::Unknown`], the same matcher
//!    reqwest's `system-proxy` feature would have used (hyper-util
//!    `Matcher::from_system`: `*_PROXY`/`NO_PROXY` env, then Windows
//!    `ProxyEnable`/`ProxyServer`/`ProxyOverride` or macOS SystemConfiguration).
//!    It has to be called explicitly: `ClientBuilder::proxy` switches reqwest's
//!    automatic system proxy off (reqwest 0.13.5 `client.rs`, `auto_sys_proxy =
//!    false`), so without this step adding PAC would have silently dropped the
//!    static proxy.
//!
//! A PAC that fails (script unreachable, script error) is never silent: the call
//! falls back to step 3 and the failure is reported ONCE per failing episode as
//! `proxy_pac_failed:<win32 code>` — to stderr, and to the hook registered with
//! [`set_error_hook`] (the device status' `last_error`). A later success ends the
//! episode, so the next failure is reported again.
//!
//! TLS is not decided here: reqwest's `rustls` feature verifies against the OS
//! trust store (rustls-platform-verifier), pinned by a test below.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use base64::Engine as _;
use hyper_util::client::proxy::matcher::Matcher;
use url::Url;

#[cfg(windows)]
#[path = "proxy_windows.rs"]
mod windows;

/// How long a PAC answer for one origin is reused. Evaluating a PAC (and, with
/// auto-detect, discovering it) is a blocking WinHTTP call on the connect path;
/// five minutes keeps that off almost every request while a network change
/// (VPN on/off) is picked up within minutes, not at the next app start.
pub const CACHE_TTL: Duration = Duration::from_secs(5 * 60);

/// Error code prefix for a PAC that could not be evaluated.
pub const PAC_FAILED: &str = "proxy_pac_failed";

/// What a [`ProxySource`] says about one target URL.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Decision {
    /// Connect to the target itself.
    Direct,
    /// Connect through this proxy.
    Proxy(Url),
    /// This source has nothing to say: the static system proxy decides.
    Unknown,
}

/// The injectable seam: where PAC-style, per-URL proxy decisions come from.
pub trait ProxySource: Send + Sync {
    fn decide(&self, target: &Url) -> Decision;
}

/// What one platform PAC/WPAD evaluation returned.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PacAnswer {
    /// The user has neither an auto-config URL nor auto-detect (or auto-detect
    /// found no WPAD on this network): the static configuration applies.
    NotConfigured,
    Direct,
    Proxy(Url),
    /// The PAC could not be evaluated; the platform error code.
    Failed(u32),
}

/// One raw, uncached PAC/WPAD evaluation (the platform half).
pub trait PacResolver: Send + Sync {
    fn resolve(&self, target: &Url) -> PacAnswer;
}

type Reporter = Box<dyn Fn(&str) + Send + Sync>;

/// A [`ProxySource`] over a [`PacResolver`]: caches per origin, maps a failure
/// to [`Decision::Unknown`] (static fallback) and reports it once per episode.
pub struct CachedPac<R> {
    resolver: R,
    ttl: Duration,
    cache: Mutex<HashMap<String, (Instant, Decision)>>,
    failing: AtomicBool,
    report: Reporter,
}

impl<R: PacResolver> CachedPac<R> {
    pub fn new(resolver: R, ttl: Duration, report: impl Fn(&str) + Send + Sync + 'static) -> Self {
        Self {
            resolver,
            ttl,
            cache: Mutex::new(HashMap::new()),
            failing: AtomicBool::new(false),
            report: Box::new(report),
        }
    }

    /// [`ProxySource::decide`] at an explicit instant (tests drive the clock).
    pub fn decide_at(&self, target: &Url, now: Instant) -> Decision {
        let key = target.origin().ascii_serialization();
        if let Some((at, decision)) = self.cache.lock().expect("proxy cache poisoned").get(&key)
            && now.saturating_duration_since(*at) < self.ttl
        {
            return decision.clone();
        }
        // Resolved without holding the lock: the call may block on the network.
        let decision = match self.resolver.resolve(target) {
            PacAnswer::Failed(code) => {
                if !self.failing.swap(true, Ordering::SeqCst) {
                    (self.report)(&format!("{PAC_FAILED}:{code}"));
                }
                Decision::Unknown
            }
            answer => {
                self.failing.store(false, Ordering::SeqCst);
                match answer {
                    PacAnswer::Direct => Decision::Direct,
                    PacAnswer::Proxy(proxy) => Decision::Proxy(proxy),
                    _ => Decision::Unknown,
                }
            }
        };
        let mut cache = self.cache.lock().expect("proxy cache poisoned");
        cache.retain(|_, (at, _)| now.saturating_duration_since(*at) < self.ttl);
        cache.insert(key, (now, decision.clone()));
        decision
    }
}

impl<R: PacResolver> ProxySource for CachedPac<R> {
    fn decide(&self, target: &Url) -> Decision {
        self.decide_at(target, Instant::now())
    }
}

/// The source on an OS without a PAC implementation: always [`Decision::Unknown`].
#[cfg(not(windows))]
struct NoPac;

#[cfg(not(windows))]
impl ProxySource for NoPac {
    fn decide(&self, _target: &Url) -> Decision {
        Decision::Unknown
    }
}

/// `true` for a host that never goes through a proxy.
#[cfg(cowork_sandbox)]
fn always_direct(host: &str) -> bool {
    crate::release_channel::SANDBOX_HOSTS.contains(&host)
}

#[cfg(not(cowork_sandbox))]
fn always_direct(_host: &str) -> bool {
    false
}

/// The proxy for `target`, or `None` for a direct connection.
///
/// `fallback` is the static system configuration, consulted only when `source`
/// answers [`Decision::Unknown`].
pub fn route(
    target: &Url,
    source: &dyn ProxySource,
    fallback: &dyn Fn(&Url) -> Option<Url>,
) -> Option<Url> {
    if target.host_str().is_some_and(always_direct) {
        return None;
    }
    match source.decide(target) {
        Decision::Direct => None,
        Decision::Proxy(proxy) => Some(proxy),
        Decision::Unknown => fallback(target),
    }
}

/// The static proxy `matcher` picks for `target`, credentials included.
///
/// hyper-util hands credentials back separately from the proxy URI; they are put
/// back into the URL because reqwest parses them out of it again
/// (`Proxy::custom`), which is how an `http://user:pass@proxy` from the
/// environment keeps working exactly as with reqwest's own system proxy.
fn static_route(matcher: &Matcher, target: &Url) -> Option<Url> {
    let intercept = matcher.intercept(&target.as_str().parse().ok()?)?;
    let mut proxy = Url::parse(&intercept.uri().to_string()).ok()?;
    let credentials = match (intercept.raw_auth(), intercept.basic_auth()) {
        (Some((user, pass)), _) => Some((user.to_owned(), pass.to_owned())),
        (None, Some(header)) => decode_basic(header.as_bytes()),
        (None, None) => None,
    };
    if let Some((user, pass)) = credentials {
        proxy.set_username(&user).ok()?;
        proxy.set_password(Some(&pass)).ok()?;
    }
    Some(proxy)
}

fn decode_basic(header: &[u8]) -> Option<(String, String)> {
    let encoded = header.strip_prefix(b"Basic ")?;
    let decoded = base64::engine::general_purpose::STANDARD
        .decode(encoded)
        .ok()?;
    let (user, pass) = std::str::from_utf8(&decoded).ok()?.split_once(':')?;
    Some((user.to_owned(), pass.to_owned()))
}

/// A [`reqwest::Proxy`] deciding per URL with [`route`].
pub fn proxy_with(source: Arc<dyn ProxySource>, fallback: Matcher) -> reqwest::Proxy {
    reqwest::Proxy::custom(move |target| {
        route(target, source.as_ref(), &|t| static_route(&fallback, t))
    })
}

/// The proxy every host client uses: the process-wide system source plus the
/// static system configuration as read now (the same snapshot reqwest's own
/// `system-proxy` takes when a client is built).
pub fn host_proxy() -> reqwest::Proxy {
    proxy_with(system_source(), Matcher::from_system())
}

/// One source per process, so the WinHTTP session and the cache are shared by
/// every client.
fn system_source() -> Arc<dyn ProxySource> {
    static SOURCE: OnceLock<Arc<dyn ProxySource>> = OnceLock::new();
    SOURCE
        .get_or_init(|| {
            #[cfg(windows)]
            {
                Arc::new(CachedPac::new(
                    windows::WinHttpPac::new(),
                    CACHE_TTL,
                    report_error,
                ))
            }
            #[cfg(not(windows))]
            {
                Arc::new(NoPac)
            }
        })
        .clone()
}

type Hook = Box<dyn Fn(&str) + Send + Sync>;

static HOOK: Mutex<Option<Hook>> = Mutex::new(None);
/// A report made before any hook was registered, replayed on registration.
static PENDING: Mutex<Option<String>> = Mutex::new(None);

/// Registers where proxy errors go (the app sets `DeviceStatus.last_error`).
/// An error reported before registration is delivered immediately.
pub fn set_error_hook(hook: impl Fn(&str) + Send + Sync + 'static) {
    if let Some(code) = PENDING.lock().expect("proxy hook poisoned").take() {
        hook(&code);
    }
    *HOOK.lock().expect("proxy hook poisoned") = Some(Box::new(hook));
}

// Only the Windows PAC source reports today (macOS PAC: spec OQ-11).
#[cfg_attr(not(windows), allow(dead_code))]
fn report_error(code: &str) {
    eprintln!("agentos_cowork_proxy error={code}");
    match HOOK.lock().expect("proxy hook poisoned").as_ref() {
        Some(hook) => hook(code),
        None => *PENDING.lock().expect("proxy hook poisoned") = Some(code.to_owned()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::AtomicUsize;

    struct Fixed(Decision);

    impl ProxySource for Fixed {
        fn decide(&self, _target: &Url) -> Decision {
            self.0.clone()
        }
    }

    /// A resolver that answers from a script, counting calls.
    struct Scripted {
        answers: Mutex<Vec<PacAnswer>>,
        calls: Arc<AtomicUsize>,
    }

    impl Scripted {
        fn new(answers: Vec<PacAnswer>) -> (Self, Arc<AtomicUsize>) {
            let calls = Arc::new(AtomicUsize::new(0));
            let mut answers = answers;
            answers.reverse();
            (
                Self {
                    answers: Mutex::new(answers),
                    calls: calls.clone(),
                },
                calls,
            )
        }
    }

    impl PacResolver for Scripted {
        fn resolve(&self, _target: &Url) -> PacAnswer {
            self.calls.fetch_add(1, Ordering::SeqCst);
            self.answers
                .lock()
                .unwrap()
                .pop()
                .expect("script exhausted")
        }
    }

    /// A resolver keyed by host, like a real PAC with per-host rules.
    struct PerHost;

    impl PacResolver for PerHost {
        fn resolve(&self, target: &Url) -> PacAnswer {
            match target.host_str() {
                Some("core.corp.example") => PacAnswer::Proxy(url("http://pac-proxy:3128")),
                Some("intranet.corp.example") => PacAnswer::Direct,
                _ => PacAnswer::NotConfigured,
            }
        }
    }

    fn url(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    fn static_proxy(_: &Url) -> Option<Url> {
        Some(url("http://static-proxy:8080"))
    }

    fn collecting() -> (
        Arc<Mutex<Vec<String>>>,
        impl Fn(&str) + Send + Sync + 'static,
    ) {
        let seen = Arc::new(Mutex::new(Vec::new()));
        let sink = seen.clone();
        (seen, move |code: &str| {
            sink.lock().unwrap().push(code.to_owned())
        })
    }

    #[test]
    fn each_url_gets_the_proxy_its_pac_names() {
        let (_, report) = collecting();
        let source = CachedPac::new(PerHost, CACHE_TTL, report);
        assert_eq!(
            route(
                &url("https://core.corp.example/api"),
                &source,
                &static_proxy
            ),
            Some(url("http://pac-proxy:3128"))
        );
        // PAC said DIRECT: the static proxy must NOT be consulted.
        assert_eq!(
            route(
                &url("https://intranet.corp.example/"),
                &source,
                &static_proxy
            ),
            None
        );
        // No PAC rule at all: the static configuration decides.
        assert_eq!(
            route(&url("https://updates.example.com/"), &source, &static_proxy),
            Some(url("http://static-proxy:8080"))
        );
    }

    #[cfg(cowork_sandbox)]
    #[test]
    fn a_sandbox_host_is_direct_even_when_the_source_names_a_proxy() {
        let source = Fixed(Decision::Proxy(url("http://pac-proxy:3128")));
        for host in crate::release_channel::SANDBOX_HOSTS {
            let target = url(&format!("https://{host}:8443/api"));
            assert_eq!(route(&target, &source, &static_proxy), None, "{host}");
        }
        // A real host on the same build still follows the source.
        assert_eq!(
            route(&url("https://example.com/"), &source, &static_proxy),
            Some(url("http://pac-proxy:3128"))
        );
    }

    #[cfg(not(cowork_sandbox))]
    #[test]
    fn a_non_sandbox_build_has_no_direct_exception() {
        let source = Fixed(Decision::Proxy(url("http://pac-proxy:3128")));
        assert_eq!(
            route(
                &url("https://agentos.test:8443/api"),
                &source,
                &static_proxy
            ),
            Some(url("http://pac-proxy:3128"))
        );
    }

    #[test]
    fn a_failed_pac_falls_back_to_static_and_is_reported_once_per_episode() {
        let (seen, report) = collecting();
        let (resolver, _) = Scripted::new(vec![
            PacAnswer::Failed(12167),
            PacAnswer::Failed(12167),
            PacAnswer::Direct,
            PacAnswer::Failed(12178),
        ]);
        let source = CachedPac::new(resolver, Duration::ZERO, report);
        let target = url("https://core.corp.example/");
        assert_eq!(
            route(&target, &source, &static_proxy),
            static_proxy(&target)
        );
        assert_eq!(
            route(&target, &source, &static_proxy),
            static_proxy(&target)
        );
        assert_eq!(*seen.lock().unwrap(), vec!["proxy_pac_failed:12167"]);
        // Recovery ends the episode; the next failure is a new report.
        assert_eq!(route(&target, &source, &static_proxy), None);
        route(&target, &source, &static_proxy);
        assert_eq!(
            *seen.lock().unwrap(),
            vec!["proxy_pac_failed:12167", "proxy_pac_failed:12178"]
        );
    }

    #[test]
    fn answers_are_cached_per_origin_for_the_ttl() {
        let (_, report) = collecting();
        let (resolver, calls) = Scripted::new(vec![
            PacAnswer::Proxy(url("http://a:1")),
            PacAnswer::Direct,
            PacAnswer::Proxy(url("http://b:2")),
        ]);
        let ttl = Duration::from_secs(300);
        let source = CachedPac::new(resolver, ttl, report);
        let t0 = Instant::now();
        let core = url("https://core.corp.example/x");
        let other = url("https://other.corp.example/");
        assert_eq!(
            source.decide_at(&core, t0),
            Decision::Proxy(url("http://a:1"))
        );
        // Same origin, other path, inside the TTL: no second evaluation.
        let same_origin = url("https://core.corp.example/y?z=1");
        assert_eq!(
            source.decide_at(&same_origin, t0 + ttl / 2),
            Decision::Proxy(url("http://a:1"))
        );
        assert_eq!(calls.load(Ordering::SeqCst), 1);
        // Another origin is its own entry.
        assert_eq!(source.decide_at(&other, t0), Decision::Direct);
        assert_eq!(calls.load(Ordering::SeqCst), 2);
        // Expired: evaluated again.
        assert_eq!(
            source.decide_at(&core, t0 + ttl),
            Decision::Proxy(url("http://b:2"))
        );
        assert_eq!(calls.load(Ordering::SeqCst), 3);
    }

    #[test]
    fn the_static_fallback_keeps_proxy_credentials() {
        let http = Matcher::builder()
            .all("http://us%40er:p%3Ass@proxy.corp:3128")
            .build();
        let proxy = static_route(&http, &url("https://core.example/")).unwrap();
        assert_eq!(proxy.host_str(), Some("proxy.corp"));
        assert_eq!(proxy.port(), Some(3128));
        assert_eq!(proxy.username(), "us%40er");
        assert_eq!(proxy.password(), Some("p%3Ass"));

        let socks = Matcher::builder()
            .all("socks5h://u:p@proxy.corp:1080")
            .build();
        let proxy = static_route(&socks, &url("https://core.example/")).unwrap();
        assert_eq!((proxy.scheme(), proxy.username()), ("socks5h", "u"));

        let bypass = Matcher::builder()
            .all("http://proxy.corp:3128")
            .no("core.example")
            .build();
        assert_eq!(static_route(&bypass, &url("https://core.example/")), None);
    }

    #[test]
    fn an_error_reported_before_the_hook_is_replayed_to_it() {
        report_error("proxy_pac_failed:1");
        let (seen, hook) = collecting();
        set_error_hook(hook);
        report_error("proxy_pac_failed:2");
        let seen = seen.lock().unwrap();
        assert!(
            seen.ends_with(&["proxy_pac_failed:2".to_owned()]),
            "{seen:?}"
        );
        assert!(seen.contains(&"proxy_pac_failed:1".to_owned()), "{seen:?}");
    }

    /// A client really connects through the proxy [`proxy_with`] names: a
    /// plain-http request arrives at the fake proxy in absolute form.
    #[tokio::test]
    async fn a_client_sends_the_request_to_the_named_proxy() {
        use std::io::{Read as _, Write as _};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let proxy = url(&format!("http://{}", listener.local_addr().unwrap()));
        let accepted = std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let mut buf = [0u8; 1024];
            let n = stream.read(&mut buf).unwrap();
            stream
                .write_all(b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\n\r\n")
                .unwrap();
            String::from_utf8_lossy(&buf[..n]).into_owned()
        });
        let client = reqwest::Client::builder()
            .proxy(proxy_with(
                Arc::new(Fixed(Decision::Proxy(proxy))),
                Matcher::builder().build(),
            ))
            .build()
            .unwrap();
        let status = client
            .get("http://upstream.invalid/ping")
            .send()
            .await
            .unwrap()
            .status();
        assert_eq!(status.as_u16(), 204);
        assert!(
            accepted
                .join()
                .unwrap()
                .starts_with("GET http://upstream.invalid/ping ")
        );
    }

    /// R-9 TLS: certificates are verified against the OS trust store, so a
    /// company CA pushed by GPO/MDM is trusted. A CI test cannot install a CA
    /// that exists ONLY in the OS store, so this pins the mechanism instead —
    /// reqwest with `rustls` (⇒ rustls-platform-verifier), never webpki-roots
    /// or native-tls — and goes red if someone switches it. The behaviour itself
    /// is measured on a real machine (lane L6).
    #[test]
    fn tls_verifies_against_the_system_trust_store() {
        let manifest = include_str!("../Cargo.toml");
        let line = manifest
            .lines()
            .find(|l| l.starts_with("reqwest = "))
            .expect("reqwest dependency line");
        assert!(line.contains("default-features = false"), "{line}");
        assert!(line.contains("\"rustls\""), "{line}");
        assert!(line.contains("\"system-proxy\""), "{line}");
        for forbidden in ["native-tls", "rustls-no-provider", "webpki"] {
            assert!(!line.contains(forbidden), "{forbidden} in {line}");
        }

        let lock = include_str!("../Cargo.lock");
        let blocks: Vec<&str> = lock
            .split("[[package]]")
            .filter(|b| b.contains("\nname = \"reqwest\"\n"))
            .collect();
        assert_eq!(blocks.len(), 1, "exactly one reqwest in the tree");
        assert!(
            blocks[0].contains("\"rustls-platform-verifier\""),
            "{}",
            blocks[0]
        );
        assert!(!blocks[0].contains("webpki-roots"), "{}", blocks[0]);
    }
}
