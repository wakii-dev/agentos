//! The loopback leg of the login: a one-shot listener on 127.0.0.1 that waits
//! for the browser redirect, and the cancel switch that ends that wait early
//! (GitLab #2804).
//!
//! **Why a cancel switch.** The wait used to end only on a callback or after
//! [`CALLBACK_TIMEOUT`]. A person who closes the tab, or lands on a Keycloak
//! error page, then sat on "waiting" for five minutes with no way out. Every
//! wait now holds a [`LoginTicket`]; the wait checks it on every tick (at most
//! one second apart) and ends with [`AuthError::Cancelled`] once it is stale.
//!
//! **One login at a time.** [`LOGIN_GATE`] hands out tickets by generation:
//! starting a new login or pressing "Huỷ" moves the generation on, so an older
//! wait ends as cancelled and — checked again after the token exchange — can
//! never adopt tokens over the newer one.

use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, LazyLock};
use std::time::{Duration, Instant};

use super::browser_page::Page;
use super::logout::{SIGNED_OUT_PATH, is_signed_out};
use super::{AuthError, CALLBACK_PATH, parse_callback};

/// How long the listener waits for the browser redirect before giving up (login and logout).
const CALLBACK_TIMEOUT: Duration = Duration::from_secs(300);

/// Longest gap between two cancel checks while waiting.
const WAIT_TICK: Duration = Duration::from_secs(1);

/// The process-wide login gate: the one the `auth_login` / `auth_login_cancel`
/// commands share.
pub static LOGIN_GATE: LazyLock<LoginGate> = LazyLock::new(LoginGate::default);

/// Hands out [`LoginTicket`]s; any newer ticket or a cancel makes older ones stale.
#[derive(Debug, Default)]
pub struct LoginGate {
    generation: Arc<AtomicU64>,
}

impl LoginGate {
    /// Starts a login. Every ticket handed out before this one becomes stale,
    /// which is what makes a new `auth_login` supersede one still waiting.
    pub fn begin(&self) -> LoginTicket {
        let mine = self.generation.fetch_add(1, Ordering::AcqRel) + 1;
        LoginTicket {
            generation: Arc::clone(&self.generation),
            mine,
        }
    }

    /// Ends whatever login is waiting. A no-op when none is.
    pub fn cancel(&self) {
        self.generation.fetch_add(1, Ordering::AcqRel);
    }
}

/// One login attempt's claim on the gate.
#[derive(Debug)]
pub struct LoginTicket {
    generation: Arc<AtomicU64>,
    mine: u64,
}

impl LoginTicket {
    /// `true` once a cancel or a newer login has moved the gate on.
    pub fn is_cancelled(&self) -> bool {
        self.generation.load(Ordering::Acquire) != self.mine
    }

    /// `Err(Cancelled)` when stale: the guard before anything is adopted.
    pub fn check(&self) -> Result<(), AuthError> {
        if self.is_cancelled() {
            Err(AuthError::Cancelled)
        } else {
            Ok(())
        }
    }
}

/// A bound loopback listener plus the redirect URI that points at it.
pub struct LoopbackRedirect {
    server: tiny_http::Server,
    redirect_uri: String,
}

impl LoopbackRedirect {
    /// Binds an ephemeral port on 127.0.0.1 **only** — never `0.0.0.0`, which
    /// would expose the callback to the local network.
    pub fn bind() -> Result<Self, AuthError> {
        Self::bind_at(CALLBACK_PATH)
    }

    /// The same listener for the browser's way back from the realm's logout (#3374).
    pub fn bind_sign_out() -> Result<Self, AuthError> {
        Self::bind_at(SIGNED_OUT_PATH)
    }

    fn bind_at(path: &str) -> Result<Self, AuthError> {
        let server =
            tiny_http::Server::http("127.0.0.1:0").map_err(|e| AuthError::Bind(e.to_string()))?;
        let port = server
            .server_addr()
            .to_ip()
            .ok_or_else(|| AuthError::Bind("no_ip_addr".into()))?
            .port();
        Ok(Self {
            redirect_uri: format!("http://127.0.0.1:{port}{path}"),
            server,
        })
    }

    pub fn redirect_uri(&self) -> &str {
        &self.redirect_uri
    }

    /// Serves until the authorization response arrives, then stops.
    ///
    /// Blocking by design — the caller runs it on a blocking task. Requests that
    /// are not the callback (a stray favicon fetch, a port scanner) get a 404 and
    /// do **not** end the wait; only a parseable callback, the timeout, or a
    /// stale `ticket` does. Takes `self`, so the listener is closed (the port
    /// freed) however the wait ends.
    pub fn wait_for_code(
        self,
        expected_state: &str,
        ticket: &LoginTicket,
    ) -> Result<String, AuthError> {
        self.wait_until(expected_state, ticket, Instant::now() + CALLBACK_TIMEOUT)
    }

    fn wait_until(
        self,
        expected_state: &str,
        ticket: &LoginTicket,
        deadline: Instant,
    ) -> Result<String, AuthError> {
        while Instant::now() < deadline {
            ticket.check()?;
            let remaining = deadline.saturating_duration_since(Instant::now());
            let incoming = self
                .server
                .recv_timeout(remaining.min(WAIT_TICK))
                .map_err(|e| AuthError::Bind(e.to_string()))?;
            let Some(request) = incoming else { continue };
            let target = request.url().to_string();
            let outcome = parse_callback(&target, expected_state);
            let page = match &outcome {
                Ok(_) => Page::SignedIn,
                Err(AuthError::MissingCode) => Page::BadRequest,
                Err(_) => Page::SignInFailed,
            };
            // Answer before returning so the browser tab does not hang; a failed
            // write must not lose an otherwise valid code.
            let _ = request.respond(answer(page));
            match outcome {
                Ok(code) => return Ok(code),
                // A 404-ish request (wrong path) is noise: keep waiting.
                Err(AuthError::MissingCode) if !target.starts_with(CALLBACK_PATH) => continue,
                Err(err) => return Err(err),
            }
        }
        Err(AuthError::Timeout)
    }

    /// Serves until the browser comes back from the realm's logout with `expected_state`
    /// (`true`), or gives up after [`CALLBACK_TIMEOUT`] (`false`): a closed tab or a
    /// confirmation nobody clicks must not keep the session alive for long. Anything else
    /// that knocks gets a 404 and does not end the wait. Blocking, like the login wait.
    pub fn wait_for_sign_out(self, expected_state: &str) -> bool {
        self.wait_sign_out_until(expected_state, Instant::now() + CALLBACK_TIMEOUT)
    }

    fn wait_sign_out_until(self, expected_state: &str, deadline: Instant) -> bool {
        while Instant::now() < deadline {
            let remaining = deadline.saturating_duration_since(Instant::now());
            let request = match self.server.recv_timeout(remaining.min(WAIT_TICK)) {
                Ok(Some(request)) => request,
                Ok(None) => continue,
                Err(_) => return false,
            };
            let back = is_signed_out(request.url(), expected_state);
            let _ = request.respond(answer(if back {
                Page::SignedOut
            } else {
                Page::NotFound
            }));
            if back {
                return true;
            }
        }
        false
    }
}

/// The page for the browser (#3375): static HTML that loads and runs nothing, which the
/// Content-Security-Policy states as well.
fn answer(page: Page) -> tiny_http::Response<std::io::Cursor<Vec<u8>>> {
    let header = |line: &str| {
        line.parse::<tiny_http::Header>()
            .expect("static header parses")
    };
    tiny_http::Response::from_string(page.html())
        .with_status_code(page.status())
        .with_header(header("Content-Type: text/html; charset=utf-8"))
        .with_header(header(
            "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'",
        ))
        .with_header(header("Cache-Control: no-store"))
}

#[cfg(test)]
mod tests {
    use super::*;

    use std::io::{Read as _, Write as _};
    use std::net::TcpStream;

    fn far_deadline() -> Instant {
        Instant::now() + Duration::from_secs(30)
    }

    #[test]
    fn a_cancel_ends_the_wait_quickly_and_frees_the_port() {
        let gate = LoginGate::default();
        let ticket = gate.begin();
        let redirect = LoopbackRedirect::bind().expect("bind loopback");
        let addr = redirect
            .redirect_uri()
            .trim_start_matches("http://")
            .trim_end_matches(CALLBACK_PATH)
            .to_string();
        let started = Instant::now();
        let waiter =
            std::thread::spawn(move || redirect.wait_until("st-1", &ticket, far_deadline()));
        std::thread::sleep(Duration::from_millis(200));
        gate.cancel();
        let outcome = waiter.join().expect("wait thread");
        assert_eq!(outcome, Err(AuthError::Cancelled));
        assert_eq!(outcome.unwrap_err().code(), "login_cancelled");
        // One tick plus scheduling slack — not the five-minute timeout.
        assert!(
            started.elapsed() < Duration::from_secs(3),
            "{:?}",
            started.elapsed()
        );
        // The listener went with the wait: nothing answers on its port any more. tiny_http closes
        // it on its own accept thread (not joined on drop), so allow it a short while (#3155).
        let freed = (0..40).any(|_| {
            if TcpStream::connect(&addr).is_err() {
                return true;
            }
            std::thread::sleep(Duration::from_millis(50));
            false
        });
        assert!(freed, "listener still bound on {addr} after 2s");
    }

    #[test]
    fn a_newer_login_supersedes_the_one_still_waiting() {
        let gate = LoginGate::default();
        let first = gate.begin();
        assert!(!first.is_cancelled());
        let second = gate.begin();
        assert!(first.is_cancelled(), "a new login makes the old wait stale");
        assert_eq!(first.check(), Err(AuthError::Cancelled));
        assert_eq!(second.check(), Ok(()));
        // The old wait ends at once; the new one is untouched.
        let redirect = LoopbackRedirect::bind().expect("bind loopback");
        assert_eq!(
            redirect.wait_until("st-1", &first, far_deadline()),
            Err(AuthError::Cancelled)
        );
        assert!(!second.is_cancelled());
        // A cancel reaches the newest ticket too.
        gate.cancel();
        assert!(second.is_cancelled());
    }

    #[test]
    fn a_ticket_cancelled_after_the_code_arrived_never_passes_the_adopt_guard() {
        // The exchange runs after the wait; `auth_login` re-checks the ticket
        // before adopting. A cancel in that gap must still win.
        let gate = LoginGate::default();
        let ticket = gate.begin();
        let redirect = LoopbackRedirect::bind().expect("bind loopback");
        let uri = redirect.redirect_uri().to_string();
        let addr = uri
            .trim_start_matches("http://")
            .trim_end_matches(CALLBACK_PATH)
            .to_string();
        let browser = std::thread::spawn(move || {
            let mut stream = TcpStream::connect(&addr).expect("connect");
            stream
                .write_all(b"GET /callback?code=c-1&state=st-1 HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
                .expect("write");
            let mut reply = String::new();
            let _ = stream.read_to_string(&mut reply);
            reply
        });
        let code = redirect
            .wait_until("st-1", &ticket, far_deadline())
            .expect("the callback carries a code");
        assert_eq!(code, "c-1");
        let reply = browser.join().expect("browser");
        assert!(reply.starts_with("HTTP/1.1 200"));
        // The Portal-styled page, not a line of plain text (#3375).
        assert!(
            reply.contains("Content-Type: text/html; charset=utf-8"),
            "{reply}"
        );
        assert!(reply.contains("Content-Security-Policy: default-src 'none'"));
        assert!(reply.contains("<h1>Đăng nhập xong</h1>"));
        assert_eq!(ticket.check(), Ok(()));
        gate.cancel();
        assert_eq!(ticket.check(), Err(AuthError::Cancelled));
    }

    /// Sends `target` to the listener behind `uri` as a browser would; the status line.
    fn knock(uri: &str, path: &str, target: &str) -> String {
        let addr = uri
            .trim_start_matches("http://")
            .trim_end_matches(path)
            .to_string();
        let mut stream = TcpStream::connect(&addr).expect("connect");
        let request = format!("GET {target} HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n");
        stream.write_all(request.as_bytes()).expect("write");
        let mut reply = String::new();
        let _ = stream.read_to_string(&mut reply);
        reply.lines().next().unwrap_or_default().to_string()
    }

    #[test]
    fn the_sign_out_wait_ends_only_when_the_browser_is_back_with_its_state() {
        let back = LoopbackRedirect::bind_sign_out().expect("bind loopback");
        let uri = back.redirect_uri().to_string();
        assert!(
            uri.starts_with("http://127.0.0.1:") && uri.ends_with("/signed-out"),
            "{uri}"
        );
        let waiter = std::thread::spawn(move || back.wait_sign_out_until("st-9", far_deadline()));
        assert_eq!(
            knock(&uri, SIGNED_OUT_PATH, "/favicon.ico"),
            "HTTP/1.1 404 Not Found"
        );
        assert_eq!(
            knock(&uri, SIGNED_OUT_PATH, "/signed-out?state=forged"),
            "HTTP/1.1 404 Not Found"
        );
        assert!(!waiter.is_finished(), "noise must not end the wait");
        assert_eq!(
            knock(&uri, SIGNED_OUT_PATH, "/signed-out?state=st-9"),
            "HTTP/1.1 200 OK"
        );
        assert!(waiter.join().expect("wait thread"));
    }

    #[test]
    fn the_sign_out_wait_gives_up_in_time() {
        let back = LoopbackRedirect::bind_sign_out().expect("bind loopback");
        let deadline = Instant::now() + Duration::from_millis(50);
        assert!(!back.wait_sign_out_until("st-9", deadline));
    }

    #[test]
    fn the_wait_still_times_out_without_a_cancel() {
        let gate = LoginGate::default();
        let ticket = gate.begin();
        let redirect = LoopbackRedirect::bind().expect("bind loopback");
        let deadline = Instant::now() + Duration::from_millis(50);
        assert_eq!(
            redirect.wait_until("st-1", &ticket, deadline),
            Err(AuthError::Timeout)
        );
    }
}
