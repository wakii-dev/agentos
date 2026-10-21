//! "Ghi thao tác" on the host side: getting Chrome and the extension ready
//! before `record.start`, and turning the extension's `record.event` frames into
//! the step counter the window shows.
//!
//! Spec `cowork-recording-reliability` (T-2). Both halves are plain units with
//! their side effects injected, so the rules are testable without a browser:
//!
//! * [`ensure_extension_connected`] — the bridge is not connected ⇒ open Chrome
//!   (which starts the extension's service worker, which connects the native
//!   host) ⇒ wait up to [`EXTENSION_WAIT`] ⇒ otherwise
//!   `record_failed:extension_not_connected`. The person used to get "chưa nối
//!   tiện ích" and had to open Chrome themselves.
//! * [`RecordProgress`] — counts `record.event` frames per recording session
//!   (reset on every start) into the [`RECORD_PROGRESS_EVENT`] payload.

use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;

use crate::ipc::IpcError;
use crate::native::ExtensionFrame;

/// How long `record_start` waits for the extension after opening Chrome.
/// R-4: a fresh Chrome must be "đã nối tiện ích" within 15 s.
pub const EXTENSION_WAIT: Duration = Duration::from_secs(15);

/// How often the bridge is polled while waiting.
pub const EXTENSION_POLL: Duration = Duration::from_millis(250);

/// The `record_start` failure when the extension never connected.
pub const EXTENSION_NOT_CONNECTED: &str = "record_failed:extension_not_connected";

/// Tauri event (host → main window) emitted for every `record.event`.
pub const RECORD_PROGRESS_EVENT: &str = "record_progress";

/// Makes sure the extension is connected before a recording starts.
///
/// Already connected ⇒ returns at once and launches nothing (Chrome is running
/// and the extension is live; `record.start` itself opens the new tab).
/// Otherwise `launch` is called once and `is_connected` polled every `poll`
/// until `wait` runs out. A launch that fails (no Chrome installed) does not
/// wait: nothing will ever connect.
pub async fn ensure_extension_connected<C, L, F>(
    is_connected: C,
    launch: L,
    wait: Duration,
    poll: Duration,
) -> Result<(), IpcError>
where
    C: Fn() -> bool,
    L: FnOnce() -> F,
    F: std::future::Future<Output = Result<(), String>>,
{
    if is_connected() {
        return Ok(());
    }
    if let Err(reason) = launch().await {
        crate::edge::observe("record_chrome_launch", &format!("failed:{reason}"));
        return Err(IpcError::InvalidRequest(EXTENSION_NOT_CONNECTED.into()));
    }
    crate::edge::observe("record_chrome_launch", "opened");
    let deadline = Instant::now() + wait;
    loop {
        if is_connected() {
            return Ok(());
        }
        if Instant::now() >= deadline {
            crate::edge::observe("record_start", "failed:extension_not_connected");
            return Err(IpcError::InvalidRequest(EXTENSION_NOT_CONNECTED.into()));
        }
        tokio::time::sleep(poll).await;
    }
}

/// Opens Google Chrome (or brings it forward when it is already running).
///
/// A plain OS launch, not `tauri_plugin_opener`: the opener opens a URL or a
/// path *with* an app, and there is nothing to open here — only the browser to
/// start. `open` blocks until Launch Services has the request, so it runs on a
/// blocking thread.
pub async fn launch_chrome() -> Result<(), String> {
    tokio::task::spawn_blocking(launch_chrome_blocking)
        .await
        .map_err(|_| "join".to_string())?
}

fn launch_chrome_blocking() -> Result<(), String> {
    #[cfg(target_os = "macos")]
    let mut command = {
        let mut c = std::process::Command::new("open");
        c.args(["-a", "Google Chrome"]);
        c
    };
    #[cfg(target_os = "windows")]
    let mut command = {
        // `start`'s first quoted argument is the window title, hence the "".
        let mut c = std::process::Command::new("cmd");
        c.args(["/C", "start", "", "chrome"]);
        c
    };
    #[cfg(not(any(target_os = "macos", target_os = "windows")))]
    let mut command = std::process::Command::new("google-chrome");

    let status = command
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .status()
        .map_err(|err| err.kind().to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err(format!("exit:{}", status.code().unwrap_or(-1)))
    }
}

/// The [`RECORD_PROGRESS_EVENT`] payload.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct RecordProgressEvent {
    /// Steps recorded so far in this session.
    pub steps: u64,
    /// The latest step's action (`navigate`, `click`, `fill`, …).
    pub last_action: String,
}

/// Per-session `record.event` counter.
#[derive(Debug, Default)]
pub struct RecordProgress {
    steps: Mutex<u64>,
}

impl RecordProgress {
    /// A new recording session starts at zero.
    pub fn reset(&self) {
        *self.steps.lock().expect("record progress poisoned") = 0;
    }

    /// Counts one `record.event`; any other frame (a replay's progress) is not
    /// a recorded step and yields nothing.
    pub fn on_frame(&self, frame: &ExtensionFrame) -> Option<RecordProgressEvent> {
        if frame.kind != "record.event" {
            return None;
        }
        let steps = {
            let mut steps = self.steps.lock().expect("record progress poisoned");
            *steps += 1;
            *steps
        };
        let last_action = frame.str_field("action").unwrap_or("unknown").to_string();
        // The action is an enum value from the extension, never page content.
        crate::edge::observe(
            "record_event",
            &format!("steps={steps} action={last_action}"),
        );
        Some(RecordProgressEvent { steps, last_action })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};

    const FAST: Duration = Duration::from_millis(5);

    #[tokio::test]
    async fn a_connected_extension_launches_nothing() {
        let launched = AtomicUsize::new(0);
        ensure_extension_connected(
            || true,
            || {
                launched.fetch_add(1, Ordering::SeqCst);
                async { Ok(()) }
            },
            Duration::from_millis(50),
            FAST,
        )
        .await
        .expect("connected");
        assert_eq!(launched.load(Ordering::SeqCst), 0);
    }

    #[tokio::test]
    async fn chrome_is_opened_and_the_wait_ends_when_the_extension_connects() {
        // RED when the launch is dropped: nothing would ever connect, and the
        // person is back to "chưa nối tiện ích — hãy mở Chrome".
        let connected = Arc::new(AtomicBool::new(false));
        let launched = AtomicUsize::new(0);
        let flag = connected.clone();
        ensure_extension_connected(
            || connected.load(Ordering::SeqCst),
            move || {
                launched.fetch_add(1, Ordering::SeqCst);
                // Chrome starts, its service worker connects a bit later.
                std::thread::spawn(move || {
                    std::thread::sleep(Duration::from_millis(30));
                    flag.store(true, Ordering::SeqCst);
                });
                async { Ok(()) }
            },
            Duration::from_secs(5),
            FAST,
        )
        .await
        .expect("the extension connected within the wait");
    }

    #[tokio::test]
    async fn an_extension_that_never_connects_is_a_named_failure() {
        // RED when the wait is unbounded or the error loses its reason.
        let started = Instant::now();
        let err = ensure_extension_connected(
            || false,
            || async { Ok(()) },
            Duration::from_millis(60),
            FAST,
        )
        .await
        .expect_err("never connected");
        assert_eq!(
            err.to_string(),
            "invalid_request:record_failed:extension_not_connected"
        );
        assert!(started.elapsed() < Duration::from_secs(2), "bounded wait");
    }

    #[tokio::test]
    async fn a_chrome_that_cannot_be_opened_fails_without_waiting() {
        let started = Instant::now();
        let err = ensure_extension_connected(
            || false,
            || async { Err("NotFound".to_string()) },
            Duration::from_secs(30),
            FAST,
        )
        .await
        .expect_err("no chrome");
        assert_eq!(
            err.to_string(),
            "invalid_request:record_failed:extension_not_connected"
        );
        assert!(started.elapsed() < Duration::from_secs(1));
    }

    fn frame(kind: &str, action: Option<&str>) -> ExtensionFrame {
        let mut body = serde_json::Map::new();
        body.insert("seq".into(), serde_json::json!(1));
        if let Some(a) = action {
            body.insert("action".into(), serde_json::json!(a));
        }
        ExtensionFrame {
            id: "nm_1".into(),
            kind: kind.into(),
            body,
        }
    }

    #[test]
    fn record_events_are_counted_per_session() {
        // RED when the counter is not reset on start: the second recording
        // would open at "3 bước" before the person did anything.
        let progress = RecordProgress::default();
        assert_eq!(
            progress.on_frame(&frame("record.event", Some("navigate"))),
            Some(RecordProgressEvent {
                steps: 1,
                last_action: "navigate".into()
            })
        );
        progress.on_frame(&frame("record.event", Some("click")));
        assert_eq!(
            progress
                .on_frame(&frame("record.event", Some("fill")))
                .unwrap(),
            RecordProgressEvent {
                steps: 3,
                last_action: "fill".into()
            }
        );
        progress.reset();
        assert_eq!(
            progress
                .on_frame(&frame("record.event", Some("click")))
                .unwrap()
                .steps,
            1
        );
    }

    #[test]
    fn a_replay_event_is_not_a_recorded_step() {
        let progress = RecordProgress::default();
        assert_eq!(
            progress.on_frame(&frame("replay.event", Some("click"))),
            None
        );
        assert_eq!(
            progress.on_frame(&frame("record.event", None)).unwrap(),
            RecordProgressEvent {
                steps: 1,
                last_action: "unknown".into()
            }
        );
    }

    #[test]
    fn the_event_payload_is_the_contract_shape() {
        // host → UI contract: `{"steps":<int>,"last_action":"<action>"}`.
        let payload = serde_json::to_value(RecordProgressEvent {
            steps: 2,
            last_action: "click".into(),
        })
        .unwrap();
        assert_eq!(
            payload,
            serde_json::json!({"steps": 2, "last_action": "click"})
        );
        assert_eq!(RECORD_PROGRESS_EVENT, "record_progress");
    }
}
