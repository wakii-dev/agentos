//! "Ghi thao tác" on the host side: getting the browser and the extension ready
//! before `record.start`, and turning the extension's `record.event` frames into
//! the step counter the window shows.
//!
//! Spec `cowork-recording-reliability` (T-2). Both halves are plain units with
//! their side effects injected, so the rules are testable without a browser:
//!
//! * [`ensure_extension_connected`] — the bridge is not connected ⇒ open the
//!   browser ([`launch_browser`]: the one the bridge named, else Chrome/Edge in
//!   the channel's order — R-12), which starts the extension's service worker,
//!   which connects the native host ⇒ wait up to [`EXTENSION_WAIT`] ⇒ otherwise
//!   `record_failed:extension_not_connected`. The person used to get "chưa nối
//!   tiện ích" and had to open Chrome themselves.
//! * [`RecordProgress`] — counts `record.event` frames per recording session
//!   (reset on every start) into the [`RECORD_PROGRESS_EVENT`] payload.

use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;

use crate::ipc::IpcError;
use crate::native::ExtensionFrame;
use crate::release_channel::{self, Browser};

/// How long `record_start` waits for the extension after opening the browser.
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
/// Already connected ⇒ returns at once and launches nothing (the browser is running
/// and the extension is live; `record.start` itself opens the new tab).
/// Otherwise `launch` is called once and `is_connected` polled every `poll`
/// until `wait` runs out. A launch that fails (no browser installed) does not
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
        crate::edge::observe("record_browser_launch", &format!("failed:{reason}"));
        return Err(IpcError::InvalidRequest(EXTENSION_NOT_CONNECTED.into()));
    }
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

/// The launch failure when none of the candidate browsers is installed.
pub const BROWSER_NOT_INSTALLED: &str = "browser_not_installed";

/// Why one browser could not be opened.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LaunchError {
    /// Not on this machine: the next browser is tried.
    NotInstalled,
    /// Installed but the launch itself failed: stop, with the reason.
    Failed(String),
}

/// The browsers "Bắt đầu ghi" tries, in order (R-12): the one whose extension
/// the bridge last named first, then this channel's fallback order
/// ([`release_channel::BROWSER_ORDER`]) without repeating it.
pub fn launch_order(connected: Option<Browser>, order: &[Browser]) -> Vec<Browser> {
    connected
        .into_iter()
        .chain(order.iter().copied().filter(|b| Some(*b) != connected))
        .collect()
}

/// Opens the first of `candidates` that is installed, and says which.
///
/// Not installed ⇒ the next one; a browser that is installed but fails to start
/// ⇒ that reason (another browser would hide a real fault); none installed ⇒
/// [`BROWSER_NOT_INSTALLED`].
pub fn open_first<O>(candidates: &[Browser], mut open: O) -> Result<Browser, String>
where
    O: FnMut(Browser) -> Result<(), LaunchError>,
{
    for &browser in candidates {
        match open(browser) {
            Ok(()) => return Ok(browser),
            Err(LaunchError::NotInstalled) => continue,
            Err(LaunchError::Failed(reason)) => {
                return Err(format!("{}:{reason}", browser.as_str()));
            }
        }
    }
    Err(BROWSER_NOT_INSTALLED.into())
}

/// Opens the browser the extension should connect from (or brings it forward
/// when it is already running) — Chrome or Edge, per [`launch_order`].
///
/// A plain OS launch, not `tauri_plugin_opener`: the opener opens a URL or a
/// path *with* an app, and there is nothing to open here — only the browser to
/// start. Runs on a blocking thread (`open` waits for Launch Services).
pub async fn launch_browser(connected: Option<Browser>) -> Result<(), String> {
    let candidates = launch_order(connected, release_channel::BROWSER_ORDER);
    let opened = tokio::task::spawn_blocking(move || open_first(&candidates, open_browser))
        .await
        .map_err(|_| "join".to_string())??;
    crate::edge::observe("record_browser_launch", opened.as_str());
    Ok(())
}

/// macOS: `open -a`, which exits non-zero when Launch Services knows no such
/// application — the "not installed" answer.
#[cfg(target_os = "macos")]
fn open_browser(browser: Browser) -> Result<(), LaunchError> {
    let app = match browser {
        Browser::Chrome => "Google Chrome",
        Browser::Edge => "Microsoft Edge",
    };
    let status = std::process::Command::new("open")
        .args(["-a", app])
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .status()
        .map_err(|err| LaunchError::Failed(err.kind().to_string()))?;
    if status.success() {
        Ok(())
    } else {
        Err(LaunchError::NotInstalled)
    }
}

/// Windows: the browser's own executable, found through its `App Paths`
/// registration (read-only), started directly — no `cmd /C start`, so no
/// console window flashes. Not registered, or registered at a file that is
/// gone (uninstalled) ⇒ not installed.
#[cfg(windows)]
fn open_browser(browser: Browser) -> Result<(), LaunchError> {
    use std::os::windows::process::CommandExt as _;
    use windows_sys::Win32::System::Threading::CREATE_NO_WINDOW;
    let exe = match browser {
        Browser::Chrome => "chrome.exe",
        Browser::Edge => "msedge.exe",
    };
    let path = app_path(exe).ok_or(LaunchError::NotInstalled)?;
    std::process::Command::new(path)
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .spawn()
        .map(drop)
        .map_err(|err| LaunchError::Failed(err.kind().to_string()))
}

/// `HKCU` then `HKLM` `…\CurrentVersion\App Paths\<exe>` (default value), when
/// it names an existing file.
#[cfg(windows)]
fn app_path(exe: &str) -> Option<std::path::PathBuf> {
    use std::os::windows::ffi::OsStringExt as _;
    use windows_sys::Win32::System::Registry::{
        HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, RRF_RT_REG_SZ, RegGetValueW,
    };
    let key: Vec<u16> = format!(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}")
        .encode_utf16()
        .chain([0])
        .collect();
    for hive in [HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE] {
        let mut bytes = 0u32;
        let get = |data: *mut core::ffi::c_void, bytes: &mut u32| {
            // SAFETY: `key` is NUL-terminated; `data` is null (size query) or a
            // buffer of `bytes` bytes; a null value name reads the default.
            unsafe {
                RegGetValueW(
                    hive,
                    key.as_ptr(),
                    std::ptr::null(),
                    RRF_RT_REG_SZ,
                    std::ptr::null_mut(),
                    data,
                    bytes,
                )
            }
        };
        if get(std::ptr::null_mut(), &mut bytes) != 0 || bytes < 2 {
            continue;
        }
        let mut buffer = vec![0u16; (bytes as usize).div_ceil(2)];
        if get(buffer.as_mut_ptr().cast(), &mut bytes) != 0 {
            continue;
        }
        let len = buffer.iter().position(|&c| c == 0).unwrap_or(buffer.len());
        let path = std::path::PathBuf::from(std::ffi::OsString::from_wide(&buffer[..len]));
        if path.is_file() {
            return Some(path);
        }
    }
    None
}

/// Elsewhere: the launcher on `PATH`; absent ⇒ not installed.
#[cfg(not(any(target_os = "macos", windows)))]
fn open_browser(browser: Browser) -> Result<(), LaunchError> {
    let launcher = match browser {
        Browser::Chrome => "google-chrome",
        Browser::Edge => "microsoft-edge",
    };
    match std::process::Command::new(launcher)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .spawn()
    {
        Ok(_) => Ok(()),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => Err(LaunchError::NotInstalled),
        Err(err) => Err(LaunchError::Failed(err.kind().to_string())),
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

/// The `record_stop` success reply: `{status, steps}`, plus `notice` (a code)
/// when the session ended early but the steps were kept, and `effect` when the
/// extension classified the recording (TD-0674) — what the window saves with.
pub fn record_stop_success(
    steps: serde_json::Value,
    notice: Option<String>,
    effect: Option<String>,
) -> serde_json::Value {
    let mut reply = serde_json::json!({ "status": "success", "steps": steps });
    if let Some(code) = notice {
        reply["notice"] = serde_json::json!(code);
    }
    if let Some(effect) = effect {
        reply["effect"] = serde_json::json!(effect);
    }
    reply
}

/// What a recording does to the system it runs against (TD-0674, contract
/// C-1/C-3): the extension classifies it, the window passes it to
/// `record_save`, the server stores it. Absent ⇒ unclassified ⇒ the server
/// treats it as `write` (fail-closed), so it is never invented here.
pub const RECORDING_EFFECTS: &[&str] = &["read", "write"];

/// The classification the extension reported in `record.done`, if it is one
/// of [`RECORDING_EFFECTS`]. Anything else is dropped — unclassified, which
/// the server treats as write — rather than forwarded.
pub fn reported_effect(body: &serde_json::Map<String, serde_json::Value>) -> Option<String> {
    let effect = body.get("effect").and_then(|v| v.as_str())?;
    RECORDING_EFFECTS
        .contains(&effect)
        .then(|| effect.to_string())
}

/// The `effect` the window passed to `record_save`: absent stays absent;
/// anything but `read`/`write` is refused before the wire.
pub fn validated_effect(raw: Option<String>) -> Result<Option<String>, IpcError> {
    match raw {
        None => Ok(None),
        Some(effect) if RECORDING_EFFECTS.contains(&effect.as_str()) => Ok(Some(effect)),
        Some(_) => Err(IpcError::InvalidRequest("record_save_effect".into())),
    }
}

/// Adds `effect` to a save body (`POST /devices/recordings` or the PUT's
/// `{recorded_steps}`) — omitted when unclassified.
pub fn with_effect(
    mut body: serde_json::Map<String, serde_json::Value>,
    effect: Option<String>,
) -> serde_json::Value {
    if let Some(effect) = effect {
        body.insert("effect".into(), serde_json::Value::String(effect));
    }
    serde_json::Value::Object(body)
}

/// The PUT body that replaces a recording's steps: `{recorded_steps, effect?}`.
pub fn update_body(steps: Vec<serde_json::Value>, effect: Option<String>) -> serde_json::Value {
    let mut body = serde_json::Map::new();
    body.insert("recorded_steps".into(), serde_json::Value::Array(steps));
    with_effect(body, effect)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};

    const FAST: Duration = Duration::from_millis(5);

    /// A machine on which exactly `installed` browsers are installed.
    fn machine(installed: &[Browser]) -> impl FnMut(Browser) -> Result<(), LaunchError> {
        let installed = installed.to_vec();
        move |b| {
            if installed.contains(&b) {
                Ok(())
            } else {
                Err(LaunchError::NotInstalled)
            }
        }
    }

    #[test]
    fn the_browser_the_bridge_named_is_opened_first() {
        // R-12. RED when launch_order ignores `connected`: a person recording in
        // Edge would get Chrome opened (whose extension never connects).
        let order = [Browser::Chrome, Browser::Edge];
        assert_eq!(
            launch_order(Some(Browser::Edge), &order),
            vec![Browser::Edge, Browser::Chrome]
        );
        let both = machine(&[Browser::Chrome, Browser::Edge]);
        assert_eq!(
            open_first(&launch_order(Some(Browser::Edge), &order), both),
            Ok(Browser::Edge)
        );
    }

    #[test]
    fn with_nobody_connected_the_channel_order_decides() {
        assert_eq!(
            launch_order(None, &[Browser::Edge, Browser::Chrome]),
            vec![Browser::Edge, Browser::Chrome]
        );
        assert_eq!(
            launch_order(None, &[Browser::Chrome]),
            vec![Browser::Chrome]
        );
        // The connected browser is not tried twice.
        assert_eq!(
            launch_order(Some(Browser::Chrome), &[Browser::Chrome, Browser::Edge]),
            vec![Browser::Chrome, Browser::Edge]
        );
    }

    #[test]
    fn a_browser_that_is_not_installed_is_skipped_for_the_next() {
        // RED when "not installed" stops the walk: a Windows machine with only
        // Edge (the default) would never open anything.
        let mut tried = Vec::new();
        let opened = open_first(&[Browser::Chrome, Browser::Edge], |b| {
            tried.push(b);
            if b == Browser::Edge {
                Ok(())
            } else {
                Err(LaunchError::NotInstalled)
            }
        });
        assert_eq!(opened, Ok(Browser::Edge));
        assert_eq!(tried, vec![Browser::Chrome, Browser::Edge]);
    }

    #[test]
    fn no_installed_browser_is_a_named_error_and_a_failed_launch_stops() {
        assert_eq!(
            open_first(&[Browser::Chrome, Browser::Edge], machine(&[])),
            Err(BROWSER_NOT_INSTALLED.to_string())
        );
        assert_eq!(
            open_first(&[], |_| Ok(())),
            Err(BROWSER_NOT_INSTALLED.to_string())
        );
        // Installed but broken: that reason, not a silent switch to Edge.
        let mut tried = Vec::new();
        let opened = open_first(&[Browser::Chrome, Browser::Edge], |b| {
            tried.push(b);
            Err(LaunchError::Failed("permission_denied".into()))
        });
        assert_eq!(opened, Err("chrome:permission_denied".to_string()));
        assert_eq!(tried, vec![Browser::Chrome]);
    }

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

    #[test]
    fn a_save_carries_the_effect_only_when_classified() {
        // TD-0674: RED when the effect is dropped (every recording would read as
        // unclassified ⇒ write, so a download never runs without asking) or
        // when an absent one is sent as something.
        let steps = vec![serde_json::json!({"seq": 0, "action": "download"})];
        let put = update_body(steps.clone(), Some("read".into()));
        assert_eq!(put["recorded_steps"], serde_json::json!(steps));
        assert_eq!(put["effect"], "read");
        let unclassified = update_body(steps, None);
        assert!(unclassified.get("effect").is_none(), "absent ⇒ omitted");
        let post = with_effect(serde_json::Map::new(), Some("write".into()));
        assert_eq!(post, serde_json::json!({"effect": "write"}));
    }

    #[test]
    fn only_read_or_write_is_accepted_from_the_window() {
        assert_eq!(validated_effect(None).unwrap(), None);
        assert_eq!(
            validated_effect(Some("read".into())).unwrap(),
            Some("read".into())
        );
        assert_eq!(
            validated_effect(Some("write".into())).unwrap(),
            Some("write".into())
        );
        for bad in ["", "READ", "readonly", "delete"] {
            assert_eq!(
                validated_effect(Some(bad.into())).unwrap_err().to_string(),
                "invalid_request:record_save_effect",
                "{bad:?}"
            );
        }
    }

    #[test]
    fn a_stopped_recording_hands_the_window_its_effect() {
        // RED when record_stop drops the extension's classification: the
        // window then saves every recording unclassified (⇒ write).
        let reply = record_stop_success(serde_json::json!([]), None, Some("read".into()));
        assert_eq!(
            reply,
            serde_json::json!({"status": "success", "steps": [], "effect": "read"})
        );
    }

    #[test]
    fn the_extension_effect_is_forwarded_only_when_it_is_a_known_value() {
        let body = |v: serde_json::Value| v.as_object().cloned().unwrap();
        assert_eq!(
            reported_effect(&body(serde_json::json!({"effect": "read"}))),
            Some("read".into())
        );
        assert_eq!(
            reported_effect(&body(serde_json::json!({"effect": "maybe"}))),
            None
        );
        assert_eq!(
            reported_effect(&body(serde_json::json!({"effect": 1}))),
            None
        );
        assert_eq!(reported_effect(&body(serde_json::json!({}))), None);
    }
}
