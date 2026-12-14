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

use super::{AuthError, CALLBACK_PATH, parse_callback};

/// How long the listener waits for the browser redirect before giving up.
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
        let server =
            tiny_http::Server::http("127.0.0.1:0").map_err(|e| AuthError::Bind(e.to_string()))?;
        let port = server
            .server_addr()
            .to_ip()
            .ok_or_else(|| AuthError::Bind("no_ip_addr".into()))?
            .port();
        Ok(Self {
            redirect_uri: format!("http://127.0.0.1:{port}{CALLBACK_PATH}"),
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
            let body = match &outcome {
                Ok(_) => "Đăng nhập xong. Anh chị quay lại ứng dụng RAI Cowork nhé.",
                Err(AuthError::MissingCode) => "Yêu cầu không hợp lệ.",
                Err(_) => "Đăng nhập không thành công. Anh chị thử lại trong ứng dụng.",
            };
            let status = if outcome.is_ok() { 200 } else { 400 };
            let response = tiny_http::Response::from_string(body)
                .with_status_code(status)
                .with_header(
                    "Content-Type: text/plain; charset=utf-8"
                        .parse::<tiny_http::Header>()
                        .expect("static header parses"),
                );
            // Answer before returning so the browser tab does not hang; a failed
            // write must not lose an otherwise valid code.
            let _ = request.respond(response);
            match outcome {
                Ok(code) => return Ok(code),
                // A 404-ish request (wrong path) is noise: keep waiting.
                Err(AuthError::MissingCode) if !target.starts_with(CALLBACK_PATH) => continue,
                Err(err) => return Err(err),
            }
        }
        Err(AuthError::Timeout)
    }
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
        assert!(browser.join().expect("browser").starts_with("HTTP/1.1 200"));
        assert_eq!(ticket.check(), Ok(()));
        gate.cancel();
        assert_eq!(ticket.check(), Err(AuthError::Cancelled));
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
