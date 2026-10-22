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
//! * **"Huỷ liên kết"** — [`stop`] ends this task and closes its socket at
//!   once; `device_unlink` has already revoked the machine on the server, and
//!   a later "Liên kết máy này" starts a fresh task (TD-0598).
//! * **"Máy này đã bị thu hồi"** — a `revoke` frame, or a 403 refusal before
//!   the upgrade, wipes the link, key, rules and journal and ends this loop for
//!   good ([`crate::channel::Channel::revoke`]); a 401 stays retryable.
//!
//! The connection itself is served by [`crate::channel::Channel`], which knows
//! nothing about Tauri; [`TauriHost`] is the seam.

use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};

use futures_util::future::BoxFuture;
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_notification::NotificationExt as _;
use tokio::sync::watch;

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

/// The one supervisor task, if any.
///
/// At most one runs, so pressing "Liên kết máy này" twice does not start two
/// channels competing for the same lease. Unlike a bare "running" flag it can
/// also be **stopped** (TD-0598): "Huỷ liên kết" must close the old socket, and
/// a re-link afterwards must start a new task instead of finding the old one
/// still marked as running. Each task has an id, so an old task finishing late
/// never clears the slot of the task that replaced it.
struct RunSlot {
    current: Mutex<Option<(u64, watch::Sender<bool>)>>,
    next: AtomicU64,
}

impl RunSlot {
    const fn new() -> Self {
        Self {
            current: Mutex::new(None),
            next: AtomicU64::new(1),
        }
    }

    /// Claims the slot: `Some((id, stop))` for the new task, `None` when one is
    /// already running.
    fn start(&self) -> Option<(u64, watch::Receiver<bool>)> {
        let mut current = self.current.lock().expect("run slot poisoned");
        if current.is_some() {
            return None;
        }
        let id = self.next.fetch_add(1, Ordering::Relaxed);
        let (tx, rx) = watch::channel(false);
        *current = Some((id, tx));
        Some((id, rx))
    }

    /// Signals the running task to stop and frees the slot at once, so a
    /// [`spawn`] right after is not a no-op. `false` when nothing was running.
    fn stop(&self) -> bool {
        match self.current.lock().expect("run slot poisoned").take() {
            Some((_, tx)) => {
                let _ = tx.send(true);
                true
            }
            None => false,
        }
    }

    /// Task `id` ended on its own: free the slot if it is still that task's.
    fn finished(&self, id: u64) {
        let mut current = self.current.lock().expect("run slot poisoned");
        if matches!(current.as_ref(), Some((running, _)) if *running == id) {
            *current = None;
        }
    }

    fn is_running(&self) -> bool {
        self.current.lock().expect("run slot poisoned").is_some()
    }
}

static RUN: RunSlot = RunSlot::new();

/// Starts the channel task if one is not already running.
pub fn spawn(app: tauri::AppHandle) {
    let Some((id, stop)) = RUN.start() else {
        return;
    };
    tauri::async_runtime::spawn(async move {
        supervise(app, stop).await;
        RUN.finished(id);
    });
}

/// Stops the channel task: its socket is dropped, its jobs are aborted and its
/// journal wiped (the machine is being unlinked). `false` when none was running.
pub fn stop() -> bool {
    RUN.stop()
}

/// `true` when the channel task is attached (or trying to be).
pub fn is_running() -> bool {
    RUN.is_running()
}

/// Resolves once [`stop`] was called for this task.
async fn stopped(stop: &mut watch::Receiver<bool>) {
    // An error means the sender is gone, which only `stop` does: also a stop.
    let _ = stop.wait_for(|stopped| *stopped).await;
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
async fn supervise(app: tauri::AppHandle, mut stop: watch::Receiver<bool>) {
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
        app.state::<HostState>().device().commit_in(durable.last_in);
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
        let outcome = tokio::select! {
            biased;
            () = stopped(&mut stop) => None,
            outcome = attach_once(&host, &link, &mut channel) => Some(outcome),
        };
        let Some(outcome) = outcome else {
            unlinked(&app, &channel);
            return;
        };
        match outcome {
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
        tokio::select! {
            biased;
            () = stopped(&mut stop) => {
                unlinked(&app, &channel);
                return;
            }
            () = tokio::time::sleep(edge::backoff_delay(attempt)) => {}
        }
    }
}

/// The person unlinked this machine while the task ran: the socket is already
/// dropped with the attach future; the jobs and the journal go too.
fn unlinked(app: &tauri::AppHandle, channel: &Channel) {
    channel.abandon();
    app.state::<HostState>().device().set_online(false);
    publish(app);
    edge::observe("channel_abandoned", "unlinked");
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
    // R-20: isolated Chrome profiles live under the app's own data directory;
    // without it every connection is the default profile and no isolated job
    // runs (`profile_unavailable`), which is loud rather than wrong.
    match app.path().app_data_dir() {
        Ok(dir) => app
            .state::<HostState>()
            .device()
            .profile_host()
            .set_root(dir.join(crate::profiles::PROFILES_DIR), &bridge),
        Err(err) => edge::observe("profiles_root_unknown", &err.to_string()),
    }
    let progress = app.state::<HostState>().device().record_progress();
    let emitter = app.clone();
    bridge.on_progress(Box::new(move |frame| {
        if let Some(event) = progress.on_frame(frame) {
            let _ = emitter.emit_to(MAIN_WINDOW, crate::recording::RECORD_PROGRESS_EVENT, event);
        }
    }));
    // TD-0599: the status card's "tiện ích" line reads `bridge.is_connected()`,
    // so a connect/disconnect must republish the status the window listens to.
    let publisher = app.clone();
    bridge.on_connection_change(Box::new(move |_connected| publish(&publisher)));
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
    fn the_supervisor_starts_at_most_once_and_a_stop_frees_the_slot() {
        // RED when the guard is dropped: two channels would compete for one
        // lease, and the gateway would see the device flapping.
        let slot = RunSlot::new();
        let (first, mut stop) = slot.start().expect("the first start runs");
        assert!(slot.start().is_none(), "already running");
        assert!(slot.is_running());

        // TD-0598. RED with the old one-way flag: "Huỷ liên kết" left the old
        // task running and marked, so the re-link's spawn was a no-op.
        assert!(slot.stop());
        assert!(
            *stop.borrow_and_update(),
            "the running task is told to stop"
        );
        assert!(!slot.is_running());
        let (second, _stop) = slot.start().expect("a re-link starts a new task");
        assert_ne!(first, second);

        // The old task ending late must not free the new task's slot.
        slot.finished(first);
        assert!(slot.is_running());
        slot.finished(second);
        assert!(!slot.is_running());
        assert!(!slot.stop(), "nothing left to stop");
    }

    #[tokio::test]
    async fn a_stopped_task_wakes_from_its_wait() {
        let slot = RunSlot::new();
        let (_, mut stop) = slot.start().unwrap();
        let waiter = tokio::spawn(async move { stopped(&mut stop).await });
        slot.stop();
        tokio::time::timeout(std::time::Duration::from_secs(1), waiter)
            .await
            .expect("woken by stop")
            .unwrap();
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
