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

use std::path::Path;
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};

use futures_util::future::BoxFuture;
use tauri::{Emitter as _, Manager as _};
use tauri_plugin_notification::NotificationExt as _;
use tokio::sync::watch;

use crate::channel::{self, Channel, Stop};
use crate::contracts::EdgeJob;
use crate::edge::{self, EdgeError};
use crate::jobs;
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

/// The bridge listener's failure, kept apart from the channel's own errors.
///
/// `DeviceStatus.last_error` is one slot, and the channel loop clears it on
/// every successful attach. Without this, `native_transport:pipe_taken` (the
/// bridge could not listen, so recording can never work this session) would be
/// wiped seconds after it was set by an unrelated reconnect. The channel still
/// reports its own newer failures over it; once the channel is healthy again
/// the bridge failure is what the card shows.
struct BridgeFault(Mutex<Option<String>>);

impl BridgeFault {
    const fn new() -> Self {
        Self(Mutex::new(None))
    }

    /// The listener failed for good: remember it and show it now.
    fn record(&self, device: &DeviceRuntime, error: String) {
        *self.0.lock().expect("bridge fault poisoned") = Some(error.clone());
        device.set_error(Some(error));
    }

    /// The channel is healthy: clear ITS error, never the bridge's.
    fn channel_ok(&self, device: &DeviceRuntime) {
        device.set_error(self.0.lock().expect("bridge fault poisoned").clone());
    }
}

static BRIDGE_FAULT: BridgeFault = BridgeFault::new();

/// The channel is up: online, and its own error cleared — not the bridge's.
fn attached(fault: &BridgeFault, device: &DeviceRuntime) {
    device.set_online(true);
    fault.channel_ok(device);
}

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

/// A job the extension runs stopped for the person (a code the page asks for):
/// mark it in the queue and tell them where to go. Only a job this host holds
/// counts (the id comes from the extension), and the text is built from the
/// queue's own record of it, never from the frame. The reason is not the degrade
/// reason: the job is still RUNNING, so the window must not offer "Chạy lại".
fn on_manual_input(app: &tauri::AppHandle, frame: &crate::native::ExtensionFrame) {
    if frame.kind != "replay.event" || frame.str_field("state") != Some(jobs::MANUAL_INPUT_STATE) {
        return;
    }
    let queue = app.state::<HostState>().device().queue().clone();
    let Some(job_id) = frame.str_field("job_id") else {
        return;
    };
    let Some((site, step)) = queue.describe(job_id) else {
        return;
    };
    queue.set_waiting_for_person(job_id, true);
    let text = jobs::waiting_notice(site.as_deref(), &step);
    notify(app, &text, job_id, Some(jobs::MANUAL_INPUT_WAITING));
    publish(app);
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
            edge::observe("journal_unavailable", &err.to_string());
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

/// This machine's journal, under the app's own LOCAL data directory.
///
/// Local, not roaming (R-6): on Windows `app_data_dir()` is `%APPDATA%`
/// (Roaming), which a domain profile copies to other machines at logon — and
/// the journal is this machine's record, meaningless (and misleading) anywhere
/// else. On macOS and Linux both directories are the same path.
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
    let path_err = |err: tauri::Error| JournalError::Path(err.to_string());
    let root = app.path().app_local_data_dir().map_err(path_err)?;
    let previous = app.path().app_data_dir().map_err(path_err)?;
    move_journal_once(&previous, &root)?;
    Journal::for_device(&root, &device_id)
}

/// Moves a journal written by an earlier build (under `previous`) to `root`.
///
/// One `rename` of the whole `edge-journal` directory, so either everything
/// moved or nothing did. Fail-loud: a journal that cannot be moved, or one that
/// exists in both places, is an error — the channel then does not start
/// (`journal_unavailable`), because opening an empty journal next to the real
/// one would replay or drop the jobs it records.
fn move_journal_once(previous: &Path, root: &Path) -> Result<(), JournalError> {
    if previous == root {
        return Ok(());
    }
    let old = previous.join(crate::journal::JOURNAL_DIR);
    if !old.exists() {
        return Ok(());
    }
    let new = root.join(crate::journal::JOURNAL_DIR);
    if new.exists() {
        return Err(JournalError::Path("journal_in_two_places".into()));
    }
    let moved = std::fs::create_dir_all(root).and_then(|()| std::fs::rename(&old, &new));
    moved.map_err(|err| JournalError::Unwritable(format!("journal_move:{}", err.kind())))?;
    edge::observe("journal_moved", "app_local_data_dir");
    Ok(())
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
    attached(&BRIDGE_FAULT, state.device());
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
    crate::ipc_folder_grant::announce_after_attach(host.0.clone(), link.device_id.clone());

    channel.serve(host, &mut socket).await
}

/// Starts the native-messaging listener, so the browser extension can attach.
///
/// Also installs the bridge's progress sink: every `record.event` becomes a
/// [`crate::recording::RECORD_PROGRESS_EVENT`] to the main window, so the
/// person sees the step counter move while they work in Chrome (R-3).
pub fn spawn_bridge(app: tauri::AppHandle) {
    let bridge = app.state::<HostState>().device().bridge();
    // R-20: isolated Chrome profiles live under the app's own LOCAL data
    // directory (a browser profile is this machine's, never roamed — R-6, same
    // path as `app_data_dir` on macOS/Linux); without it every connection is
    // the default profile and no isolated job runs (`profile_unavailable`),
    // which is loud rather than wrong.
    match app.path().app_local_data_dir() {
        Ok(dir) => {
            let state = app.state::<HostState>();
            let device = state.device();
            device
                .profile_host()
                .set_root(dir.join(crate::profiles::PROFILES_DIR), &bridge);
            device.sent_marks().set_data_dir(&dir);
        }
        Err(err) => edge::observe("profiles_root_unknown", &err.to_string()),
    }
    let progress = app.state::<HostState>().device().record_progress();
    let emitter = app.clone();
    bridge.on_progress(Box::new(move |frame| {
        if let Some(event) = progress.on_frame(frame) {
            let _ = emitter.emit_to(MAIN_WINDOW, crate::recording::RECORD_PROGRESS_EVENT, event);
        }
        on_manual_input(&emitter, frame);
    }));
    // TD-0599: the status card's "tiện ích" line reads `bridge.is_connected()`,
    // so a connect/disconnect must republish the status the window listens to.
    let publisher = app.clone();
    bridge.on_connection_change(Box::new(move |_connected| publish(&publisher)));
    // R-9: a failed PAC lookup falls back to the static proxy / DIRECT; the card
    // says so once per failing episode instead of the host failing silently.
    let proxy_app = app.clone();
    crate::proxy::set_error_hook(move |code| {
        proxy_app
            .state::<HostState>()
            .device()
            .set_error(Some(code.to_string()));
        publish(&proxy_app);
    });
    tauri::async_runtime::spawn(async move {
        if let Err(err) = crate::bridge::listen(bridge).await {
            // Fail loud, in the log AND on the status card: without this
            // listener "ghi thao tác" cannot work, and the full error says why
            // (`native_transport:pipe_taken` = another process holds the pipe).
            eprintln!("agentos_cowork_native listen_failed={err}");
            BRIDGE_FAULT.record(app.state::<HostState>().device(), err.to_string());
            publish(&app);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::keychain::MemorySecretStore;

    fn device() -> DeviceRuntime {
        DeviceRuntime::new(
            Box::new(MemorySecretStore::default()),
            Box::new(MemorySecretStore::default()),
        )
    }

    fn sandbox(label: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "cowork-sup-{label}-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("sandbox");
        dir
    }

    #[test]
    fn a_bridge_failure_survives_the_channel_clearing_its_own_error() {
        // RED when `attached` goes back to `set_error(None)`: the pipe_taken the
        // bridge reported would vanish on the next healthy reconnect, and the
        // person would see a clean card and a recording button that never works.
        let fault = BridgeFault::new();
        let device = device();
        attached(&fault, &device);
        assert_eq!(device.status().last_error, None, "nothing failed yet");

        fault.record(&device, "native_transport:pipe_taken".into());
        assert_eq!(
            device.status().last_error.as_deref(),
            Some("native_transport:pipe_taken"),
            "the full error, not just its code"
        );
        // A channel failure is newer and is shown …
        device.set_error(Some("edge_connect".into()));
        assert_eq!(device.status().last_error.as_deref(), Some("edge_connect"));
        // … and when the channel is attached again the bridge failure is back.
        attached(&fault, &device);
        assert!(device.status().online);
        assert_eq!(
            device.status().last_error.as_deref(),
            Some("native_transport:pipe_taken")
        );
    }

    #[test]
    fn an_existing_journal_is_moved_once_to_the_local_data_directory() {
        // RED when open_journal stops moving: a Windows machine upgraded from a
        // build that wrote under Roaming would open an EMPTY journal and lose
        // the jobs (and the sequence mark) it had promised to keep.
        let base = sandbox("move");
        let (roaming, local) = (base.join("Roaming"), base.join("Local"));
        let old = Journal::for_device(&roaming, "dev_7c4ab9e1").expect("old journal");
        std::fs::write(old.root().join("seq.json"), b"{\"last_in\":42}").unwrap();

        move_journal_once(&roaming, &local).expect("moved");
        let moved = local.join(crate::journal::JOURNAL_DIR).join("dev_7c4ab9e1");
        assert_eq!(
            std::fs::read(moved.join("seq.json")).unwrap(),
            b"{\"last_in\":42}"
        );
        assert!(!roaming.join(crate::journal::JOURNAL_DIR).exists());
        // Once: a second launch has nothing to move and does not fail.
        move_journal_once(&roaming, &local).expect("nothing left to move");
        // Same directory (macOS, Linux): nothing to do.
        move_journal_once(&local, &local).expect("same place");
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn a_journal_in_both_places_is_refused_rather_than_picked() {
        // Fail-loud: choosing either copy silently would replay or drop jobs.
        let base = sandbox("both");
        let (roaming, local) = (base.join("Roaming"), base.join("Local"));
        Journal::for_device(&roaming, "dev_a").unwrap();
        Journal::for_device(&local, "dev_a").unwrap();
        let err = move_journal_once(&roaming, &local).unwrap_err();
        assert_eq!(err.to_string(), "journal_path:journal_in_two_places");
        assert!(
            roaming.join(crate::journal::JOURNAL_DIR).exists(),
            "nothing dropped"
        );
        let _ = std::fs::remove_dir_all(&base);
    }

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
        // A per-process temp dir, not a fixed /tmp path: on a shared build Mac another user may own it.
        let base = std::env::temp_dir().join(format!("cowork-app-data-{}", std::process::id()));
        let journal = Journal::for_device(&base, "dev_7c4ab9e1").expect("a device journal");
        assert_eq!(
            journal.root(),
            base.join(crate::journal::JOURNAL_DIR).join("dev_7c4ab9e1")
        );
        let _ = std::fs::remove_dir_all(&base);
    }
}
