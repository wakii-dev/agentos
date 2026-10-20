//! The loop that keeps this machine attached, and reports what it did.
//!
//! One task, started once the machine is linked ([`spawn`]). It connects,
//! proves possession of the device key, applies the policy pack the gateway
//! hands over, then serves frames until the socket drops — and reconnects with
//! [`crate::edge::backoff_delay`], except when the gateway *rejected* the
//! device, where retrying is pointless until something changes.
//!
//! Three user-visible behaviours live here:
//!
//! * **"Cần đăng nhập …"** — a job that degrades with `login_required` raises an
//!   OS notification and a webview event, because the window is usually in the
//!   background when a shift stops for a login (DE O-4).
//! * **The online dot** — the status card reads
//!   [`crate::runtime::DeviceRuntime::status`], which this loop keeps current.
//! * **A shift survives the app being killed** — a `job` frame is written to
//!   [`crate::journal`] and `fsync`ed *before* it is acked, and a report is
//!   kept until the gateway acks it ([`crate::channel`]).
//! * **"Máy này đã bị thu hồi"** — a `revoke` frame, or a 403 refusal before
//!   the upgrade, wipes the link, key, rules and journal and ends this loop for
//!   good ([`crate::channel::Channel::revoke`]); a 401 stays retryable.
//!
//! The connection itself is served by [`crate::channel::Channel`], which knows
//! nothing about Tauri; [`TauriHost`] is the seam.

use std::sync::atomic::{AtomicBool, Ordering};

use futures_util::future::BoxFuture;
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_notification::NotificationExt as _;

use crate::channel::{self, Channel, Stop};
use crate::contracts::EdgeJob;
use crate::edge::{self, EdgeError};
use crate::journal::{Journal, JournalError};
use crate::runtime::{self, DeviceRuntime, JobReport};
use crate::{HostState, MAIN_WINDOW};

/// Event name carrying device status changes to the webview.
pub const DEVICE_EVENT: &str = "cowork://device";

/// Event name carrying a "a shift is waiting for you" notice.
pub const NOTICE_EVENT: &str = "cowork://notice";

/// Set while a supervisor task is running, so pressing "Liên kết máy này" twice
/// does not start two channels competing for the same lease.
static RUNNING: AtomicBool = AtomicBool::new(false);

/// Starts the channel task if one is not already running.
pub fn spawn(app: tauri::AppHandle) {
    if RUNNING.swap(true, Ordering::AcqRel) {
        return;
    }
    tauri::async_runtime::spawn(async move {
        supervise(app).await;
        RUNNING.store(false, Ordering::Release);
    });
}

/// `true` when the channel task is attached (or trying to be).
pub fn is_running() -> bool {
    RUNNING.load(Ordering::Acquire)
}

/// Publishes the current status to the webview.
fn publish(app: &tauri::AppHandle) {
    let status = app.state::<HostState>().device().status();
    let _ = app.emit_to(MAIN_WINDOW, DEVICE_EVENT, status);
}

/// Raises an OS notification and a webview event for a shift that needs a
/// person — the whole point of `awaiting_login` being resolvable.
///
/// The event carries the `job_id` as well as the text: the window's "Tôi đã
/// đăng nhập" button calls `POST /devices/jobs/{job_id}/retry`, so a notice
/// without the id would leave the person with nothing to press.
fn notify(app: &tauri::AppHandle, text: &str, job_id: &str, reason: Option<&str>) {
    let _ = app
        .notification()
        .builder()
        .title("RAI Cowork")
        .body(text)
        .show();
    let _ = app.emit_to(
        MAIN_WINDOW,
        NOTICE_EVENT,
        serde_json::json!({
            "text": text,
            "job_id": job_id,
            "reason": reason,
        }),
    );
}

/// The app, as the channel loop sees it.
#[derive(Clone)]
pub struct TauriHost(pub tauri::AppHandle);

impl channel::Host for TauriHost {
    fn device(&self) -> &DeviceRuntime {
        self.0.state::<HostState>().inner().device()
    }

    fn subject(&self) -> Option<String> {
        self.0.state::<HostState>().subject()
    }

    fn publish(&self) {
        publish(&self.0);
    }

    fn notify(&self, text: &str, job_id: &str, reason: Option<&str>) {
        notify(&self.0, text, job_id, reason);
    }

    fn execute<'a>(&'a self, job: &'a EdgeJob) -> BoxFuture<'a, JobReport> {
        Box::pin(async move {
            let state = self.0.state::<HostState>();
            runtime::execute(state.device(), state.core(), job).await
        })
    }
}

/// Connect → handshake → serve → reconnect, until the device is unlinked,
/// rejected or revoked.
async fn supervise(app: tauri::AppHandle) {
    let mut attempt = 0u32;
    // The journal is opened once, before the first dial, and the channel does
    // not run without it: a machine that cannot write a job down cannot promise
    // to keep it, and acking anyway is precisely the silent loss this guards
    // (§0 — fail loud rather than degrade quietly into the old behaviour).
    let journal = match open_journal(&app) {
        Ok(journal) => journal,
        Err(err) => {
            edge::observe("journal_unavailable", err.code());
            let state = app.state::<HostState>();
            state.device().set_error(Some(err.code().to_string()));
            state.device().set_online(false);
            publish(&app);
            return;
        }
    };
    // What the previous run durably handled. Without this the counter would
    // start at zero on every launch and a frame the gateway replays would be
    // done a second time.
    let durable = journal.seq();
    if durable.last_in > 0 {
        app.state::<HostState>().device().accept_in(durable.last_in);
        edge::observe("journal_resumed", &durable.last_in.to_string());
    }
    // One channel for the life of this loop: jobs keep running across a
    // reconnect, and their reports wait in it for the next connection.
    let mut channel = Channel::new(journal, edge::HEARTBEAT_PERIOD);
    let host = TauriHost(app.clone());
    loop {
        let state = app.state::<HostState>();
        let Some(link) = state.device().link() else {
            // Unlinked (or revoked) while we were waiting: nothing to attach to.
            return;
        };
        match attach_once(&host, &link, &mut channel).await {
            Ok(Stop::Closed) => {
                // A clean close: the gateway is cycling, come back promptly.
                attempt = 0;
            }
            Ok(Stop::Revoked) => {
                edge::observe("channel_abandoned", runtime::REVOKED);
                publish(&app);
                return;
            }
            Err(err) => {
                edge::observe("channel_closed", err.code());
                if err.is_revocation() {
                    // A 403 refusal before the upgrade: the same verdict as a
                    // `revoke` frame, reached without a socket.
                    channel.revoke(state.device());
                    publish(&app);
                    edge::observe("channel_abandoned", err.code());
                    return;
                }
                state.device().set_error(Some(err.code().to_string()));
                if !runtime::should_retry(&err) {
                    state.device().set_online(false);
                    publish(&app);
                    edge::observe("channel_abandoned", err.code());
                    return;
                }
                attempt = attempt.saturating_add(1);
            }
        }
        app.state::<HostState>().device().set_online(false);
        publish(&app);
        tokio::time::sleep(edge::backoff_delay(attempt)).await;
    }
}

/// This machine's journal, under the app's own data directory.
///
/// One directory per `device_id` ([`Journal::for_device`]), so a machine that is
/// unlinked and enrolled again starts with an empty journal instead of
/// inheriting the previous registration's sequence mark.
fn open_journal(app: &tauri::AppHandle) -> Result<Journal, JournalError> {
    let device_id = app
        .state::<HostState>()
        .device()
        .status()
        .device_id
        .ok_or_else(|| JournalError::Path("unlinked".into()))?;
    let root = app
        .path()
        .app_data_dir()
        .map_err(|err| JournalError::Path(err.to_string()))?;
    Journal::for_device(&root, &device_id)
}

/// One connection, from dial to drop.
async fn attach_once(
    host: &TauriHost,
    link: &crate::device::DeviceLink,
    channel: &mut Channel,
) -> Result<Stop, EdgeError> {
    let state = host.0.state::<HostState>();
    let key = state
        .device()
        .key()
        .map_err(|e| EdgeError::Handshake(e.code().to_string()))?;

    let mut socket = edge::connect(
        state.core(),
        &link.gateway_url,
        &link.device_id,
        link.credential.expose(),
    )
    .await?;

    let mut seq = state.device().seq();
    let (hello, pack) = edge::handshake(&mut socket, &key, &mut seq).await?;
    state.device().resume_from(seq.last_out);
    state.device().set_online(true);
    state.device().set_error(None);
    edge::observe("attached", hello.lease_id.as_str());

    // The pack that came with the hello, verified on the frame's raw JSON.
    // `None` means no valid policy: the pack in force is withdrawn (A4).
    channel::apply_offer(
        state.device(),
        state.subject().as_deref(),
        pack.as_ref(),
        "hello",
    );
    publish(&host.0);

    channel.serve(host, &mut socket).await
}

/// Starts the native-messaging listener, so the browser extension can attach.
///
/// Also installs the bridge's progress sink: every `record.event` becomes a
/// [`crate::recording::RECORD_PROGRESS_EVENT`] to the main window, so the
/// person sees the step counter move while they work in Chrome (R-3).
pub fn spawn_bridge(app: tauri::AppHandle) {
    let bridge = app.state::<HostState>().device().bridge();
    let progress = app.state::<HostState>().device().record_progress();
    let emitter = app.clone();
    bridge.on_progress(Box::new(move |frame| {
        if let Some(event) = progress.on_frame(frame) {
            let _ = emitter.emit_to(MAIN_WINDOW, crate::recording::RECORD_PROGRESS_EVENT, event);
        }
    }));
    tauri::async_runtime::spawn(async move {
        if let Err(err) = crate::bridge::listen(bridge).await {
            // Fail loud in the log: without this listener "ghi thao tác" cannot
            // work, and the UI would only be able to say "chưa kết nối".
            eprintln!("agentos_cowork_native listen_failed={}", err.code());
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;

    #[test]
    fn the_supervisor_starts_at_most_once() {
        // RED when the guard is dropped: two channels would compete for one
        // lease, and the gateway would see the device flapping.
        assert!(!is_running());
        assert!(!RUNNING.swap(true, Ordering::AcqRel));
        assert!(RUNNING.swap(true, Ordering::AcqRel), "already running");
        RUNNING.store(false, Ordering::Release);
        assert!(!is_running());
    }

    #[test]
    fn the_journal_lives_under_the_app_data_directory_per_device() {
        // The path rule, without a Tauri app: one directory per device id, under
        // the journal's own folder. `open_journal` resolves the first half from
        // the app handle and hands the second half to `Journal::for_device`.
        let base = Path::new("/tmp/cowork-app-data");
        let journal = Journal::for_device(base, "dev_7c4ab9e1").expect("a device journal");
        assert_eq!(
            journal.root(),
            base.join(crate::journal::JOURNAL_DIR).join("dev_7c4ab9e1")
        );
        let _ = std::fs::remove_dir_all(base.join(crate::journal::JOURNAL_DIR));
    }
}
