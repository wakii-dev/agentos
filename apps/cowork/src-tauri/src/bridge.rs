//! The two halves of the extension channel at run time.
//!
//! * [`run_bridge`] is the process Chrome launched: it relays validated frames
//!   between Chrome's stdio and the app's per-user endpoint
//!   ([`crate::transport`]: a socket on Unix, a named pipe on Windows), and does
//!   nothing else. It holds no bearer, opens no network connection and shows no
//!   window. Its first frame to the app is `bridge.hello`, naming the browser
//!   that launched it.
//! * [`ExtensionBridge`] is the app's side: it keeps one live bridge connection
//!   per browser profile, sends a request, and resolves the matching `*.done`
//!   frame by `id`.
//!   `*.event` frames are handed to a progress sink so a long replay can report
//!   without finishing.
//!
//! Correlation is by envelope `id`, and a reply that nobody is waiting for is
//! dropped **and counted** rather than acted on — an extension must not be able
//! to complete a job the host never asked for.
//!
//! Every wait is bounded. A browser job that hangs (a page that never loads, a
//! user who walks away from a login) must end as a job the server can see,
//! never as a host that waits forever.

use std::collections::HashMap;
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

use tokio::sync::{mpsc, oneshot};

use crate::profiles::{ProfileSlot, ProfileStore};

use crate::native::{
    ExtensionFrame, NativeError, admit_origin, bridge_hello, host_frame, parse_bridge_hello,
    parse_extension_frame, read_frame, write_frame,
};
use crate::release_channel::Browser;
use crate::transport;

/// How long a request to the extension may take before the host gives up and
/// reports the job. Generous: a CQT page with a login step is slow.
pub const REQUEST_TIMEOUT: Duration = Duration::from_secs(15 * 60);

/// Queue depth toward the extension. Small on purpose — the host sends one
/// instruction per job, so a backlog means the extension is wedged.
const OUTBOUND_QUEUE: usize = 16;

/// Where `*.event` frames go while a request is in flight.
pub type ProgressSink = Box<dyn Fn(&ExtensionFrame) + Send + Sync>;

/// Told `true` when a bridge connects and `false` when the live one goes away,
/// so the host can republish the device status (TD-0599).
pub type ConnectionSink = Box<dyn Fn(bool) + Send + Sync>;

/// The app's end of the extension channel: one live connection per Chrome
/// profile ([`ProfileSlot`], spec teach-recorded-workflow-e2e R-20).
///
/// Every connection registers which profile its browser runs before it is
/// served (`bridge.hello`, [`crate::profiles`]); a request names the profile it
/// must run in, and is never served by another profile's connection.
pub struct ExtensionBridge {
    outbound: Mutex<HashMap<ProfileSlot, mpsc::Sender<serde_json::Value>>>,
    /// Waiters by envelope id, with the profile whose connection owes the answer.
    pending: Mutex<HashMap<String, (ProfileSlot, oneshot::Sender<ExtensionFrame>)>>,
    progress: Mutex<Option<ProgressSink>>,
    connection: Mutex<Option<ConnectionSink>>,
    /// The browser the latest DEFAULT-profile connection's `bridge.hello`
    /// named (R-12). Kept after that connection ends: it is the browser to
    /// reopen. Isolated profiles never set it (spec cowork-windows AD-20).
    browser: Mutex<Option<Browser>>,
    /// Where isolated profiles live, to map a `bridge.hello` to a slot. `None`
    /// until the app knows its data directory: every connection is then the
    /// default one, and no isolated job is ever served.
    profiles: Mutex<Option<ProfileStore>>,
    next_id: AtomicU64,
    /// Replies nobody was waiting for. Surfaced in the status card: a non-zero
    /// value means the extension is answering questions the host did not ask.
    orphan_replies: AtomicU64,
}

impl Default for ExtensionBridge {
    fn default() -> Self {
        Self::new()
    }
}

impl ExtensionBridge {
    pub fn new() -> Self {
        Self {
            outbound: Mutex::new(HashMap::new()),
            pending: Mutex::new(HashMap::new()),
            progress: Mutex::new(None),
            connection: Mutex::new(None),
            browser: Mutex::new(None),
            profiles: Mutex::new(None),
            next_id: AtomicU64::new(1),
            orphan_replies: AtomicU64::new(0),
        }
    }

    /// `true` when the person's own Chrome has the extension connected. The UI
    /// needs this to say "chưa cài tiện ích".
    pub fn is_connected(&self) -> bool {
        self.is_connected_in(&ProfileSlot::Default)
    }

    /// `true` when the extension of THAT profile is connected.
    pub fn is_connected_in(&self, slot: &ProfileSlot) -> bool {
        self.outbound
            .lock()
            .expect("bridge poisoned")
            .get(slot)
            .is_some_and(|tx| !tx.is_closed())
    }

    /// The browser whose extension is connected right now in the person's own
    /// (default) profile, when its bridge could tell (R-12: "Bắt đầu ghi" opens
    /// that browser). `None` when no extension is connected there or the bridge
    /// reported `unknown`. An isolated profile's connection never counts: it is
    /// a Chrome Cowork started for one row, not the person's browser (AD-20).
    pub fn connected_browser(&self) -> Option<Browser> {
        if !self.is_connected() {
            return None;
        }
        self.last_browser()
    }

    /// The browser whose extension connected most recently, connected or not
    /// (`None` before any connection, or when its bridge reported `unknown`).
    ///
    /// This is what "Bắt đầu ghi" reopens when the extension is NOT connected
    /// (R-12): a person who records in Edge closes Edge, and the next recording
    /// must open Edge again — not the channel's first browser, where the
    /// extension may not even be installed.
    pub fn last_browser(&self) -> Option<Browser> {
        *self.browser.lock().expect("bridge poisoned")
    }

    pub fn orphan_replies(&self) -> u64 {
        self.orphan_replies.load(Ordering::Relaxed)
    }

    /// Installs the progress sink. One sink; a second call replaces it.
    pub fn on_progress(&self, sink: ProgressSink) {
        *self.progress.lock().expect("bridge poisoned") = Some(sink);
    }

    /// Where isolated profiles live (`<app data>/chrome-profiles`).
    pub fn set_profiles(&self, store: ProfileStore) {
        *self.profiles.lock().expect("bridge poisoned") = Some(store);
    }

    /// The slot a relay registered for (`bridge.hello`, [`crate::profiles::hello_slot`]).
    pub fn slot_for(&self, hello: &serde_json::Value) -> ProfileSlot {
        crate::profiles::hello_slot(
            self.profiles.lock().expect("bridge poisoned").as_ref(),
            hello,
        )
    }

    /// Registers the default profile's connection (see [`Self::attach_in`]).
    pub fn attach(&self, sender: mpsc::Sender<serde_json::Value>) {
        self.attach_in(ProfileSlot::Default, sender);
    }

    /// Registers the channel of a newly connected bridge for `slot`, replacing
    /// any previous one of the same profile — Chrome restarts its native host
    /// freely, and the newest connection of a profile is its live one.
    pub fn attach_in(&self, slot: ProfileSlot, sender: mpsc::Sender<serde_json::Value>) {
        self.attach_from(slot, sender, None);
    }

    /// [`Self::attach_in`] for a connection whose `bridge.hello` named
    /// `browser`. Only the default profile's connection records it (R-12,
    /// AD-20); it is set under the same lock as the channel, so
    /// [`Self::connected_browser`] never pairs one connection with another's
    /// browser.
    pub fn attach_from(
        &self,
        slot: ProfileSlot,
        sender: mpsc::Sender<serde_json::Value>,
        browser: Option<Browser>,
    ) {
        let default = slot == ProfileSlot::Default;
        {
            let mut outbound = self.outbound.lock().expect("bridge poisoned");
            if default {
                *self.browser.lock().expect("bridge poisoned") = browser;
            }
            outbound.insert(slot, sender);
        }
        if default {
            self.connection_changed(true);
        }
    }

    /// Installs the connection sink. One sink; a second call replaces it.
    ///
    /// Without it the status card's "tiện ích" line only changed when something
    /// else happened to republish the device status (TD-0599). It follows the
    /// person's own profile, which is what that line is about.
    pub fn on_connection_change(&self, sink: ConnectionSink) {
        *self.connection.lock().expect("bridge poisoned") = Some(sink);
    }

    fn connection_changed(&self, connected: bool) {
        if let Some(sink) = self.connection.lock().expect("bridge poisoned").as_ref() {
            sink(connected);
        }
    }

    /// Forgets **this** connection and fails its profile's waiters, so a job
    /// does not hang when the extension goes away.
    ///
    /// Scoped to the sender the caller attached, because connections overlap:
    /// Chrome restarts its native host freely, so the old bridge's
    /// [`serve_connection`] regularly finishes *after* the new one has already
    /// attached. An unconditional reset would then forget the live channel — the
    /// status card would say "chưa nối tiện ích" while the extension is
    /// connected, and the waiter of a job running on the NEW connection would be
    /// dropped and reported as `extension_missing`. Another profile's connection
    /// and waiters are never touched.
    pub fn detach(&self, sender: &mpsc::Sender<serde_json::Value>) {
        let slot = {
            let mut outbound = self.outbound.lock().expect("bridge poisoned");
            let Some(slot) = outbound
                .iter()
                .find(|(_, live)| live.same_channel(sender))
                .map(|(slot, _)| slot.clone())
            else {
                // A newer bridge process already took over: its channel and its
                // waiters are not ours to clear.
                return;
            };
            outbound.remove(&slot);
            slot
        };
        self.pending
            .lock()
            .expect("bridge poisoned")
            .retain(|_, (owner, _)| *owner != slot);
        if slot == ProfileSlot::Default {
            self.connection_changed(false);
        }
    }

    /// A fresh envelope id.
    pub fn new_id(&self) -> String {
        format!("nm_{}", self.next_id.fetch_add(1, Ordering::Relaxed))
    }

    /// Sends one instruction to the person's own Chrome and waits for its `*.done`.
    pub async fn request(
        &self,
        kind: &str,
        body: serde_json::Map<String, serde_json::Value>,
    ) -> Result<ExtensionFrame, NativeError> {
        self.request_in(&ProfileSlot::Default, kind, body).await
    }

    /// Sends one instruction to the extension of `slot`'s profile and waits for
    /// its `*.done`. No connection for that profile ⇒ `native_app_not_running`,
    /// never another profile's extension.
    pub async fn request_in(
        &self,
        slot: &ProfileSlot,
        kind: &str,
        body: serde_json::Map<String, serde_json::Value>,
    ) -> Result<ExtensionFrame, NativeError> {
        let id = self.new_id();
        let frame = host_frame(kind, &id, body)?;
        let sender = {
            let guard = self.outbound.lock().expect("bridge poisoned");
            guard.get(slot).cloned().ok_or(NativeError::AppNotRunning)?
        };
        let (tx, rx) = oneshot::channel();
        self.pending
            .lock()
            .expect("bridge poisoned")
            .insert(id.clone(), (slot.clone(), tx));

        let send = sender.send(frame).await;
        if send.is_err() {
            self.pending.lock().expect("bridge poisoned").remove(&id);
            return Err(NativeError::AppNotRunning);
        }
        match tokio::time::timeout(REQUEST_TIMEOUT, rx).await {
            Ok(Ok(done)) => Ok(done),
            // The waiter was dropped: the connection went away.
            Ok(Err(_)) => Err(NativeError::AppNotRunning),
            Err(_) => {
                self.pending.lock().expect("bridge poisoned").remove(&id);
                Err(NativeError::Transport("extension_timeout".into()))
            }
        }
    }

    /// Routes one inbound frame. Called by the accept loop.
    pub fn deliver(&self, frame: ExtensionFrame) {
        self.deliver_from(&ProfileSlot::Default, frame);
    }

    /// Routes one inbound frame from `slot`'s connection. A `*.done` resolves a
    /// waiter only when that profile owes it: one profile's extension cannot
    /// complete a job sent to another.
    pub fn deliver_from(&self, slot: &ProfileSlot, frame: ExtensionFrame) {
        if frame.kind.ends_with(".event") {
            if let Some(sink) = self.progress.lock().expect("bridge poisoned").as_ref() {
                sink(&frame);
            }
            return;
        }
        let waiter = {
            let mut pending = self.pending.lock().expect("bridge poisoned");
            match pending.get(&frame.id) {
                Some((owner, _)) if owner == slot => pending.remove(&frame.id),
                _ => None,
            }
        };
        match waiter {
            Some((_, tx)) => {
                // A receiver that is already gone (the request timed out) is not
                // an error worth reporting; the job has already been decided.
                let _ = tx.send(frame);
            }
            None => {
                self.orphan_replies.fetch_add(1, Ordering::Relaxed);
                eprintln!(
                    "agentos_cowork_native orphan_reply type={} id={}",
                    frame.kind, frame.id
                );
            }
        }
    }
}

/// How long a new connection may take to say `bridge.hello`. The relay sends
/// it before anything else, so this only bounds a connection that sends nothing.
pub const HELLO_TIMEOUT: Duration = Duration::from_secs(5);

/// Serves one connected bridge until it closes — the app's ONE handshake.
///
/// The first frame must be `bridge.hello` ([`parse_bridge_hello`]), within
/// [`HELLO_TIMEOUT`]. It names both the browser (R-12) and the profile
/// ([`ExtensionBridge::slot_for`], R-20). A connection that opens with anything
/// else, ends first, or stays silent is closed with an error and never attached
/// (fail-loud — a bridge that does not introduce itself is not one this host
/// built, and is never guessed to be the person's default profile, CW-2).
///
/// Split rather than interleaved: inbound frames are validated and delivered,
/// outbound frames are written as they are queued. Returns when either
/// direction ends, which is what makes [`ExtensionBridge::detach`] run exactly
/// once per connection.
pub async fn serve_connection<S>(bridge: &ExtensionBridge, stream: S) -> Result<(), NativeError>
where
    S: tokio::io::AsyncRead + tokio::io::AsyncWrite + Unpin,
{
    let (mut reader, mut writer) = tokio::io::split(stream);
    let hello = match tokio::time::timeout(HELLO_TIMEOUT, read_frame(&mut reader)).await {
        Ok(Ok(Some(raw))) => raw,
        Ok(Ok(None)) => return Err(NativeError::Invalid("bridge_hello:missing".into())),
        Ok(Err(err)) => return Err(err),
        Err(_) => return Err(NativeError::Invalid("bridge_hello:timeout".into())),
    };
    let browser = parse_bridge_hello(&hello)?;
    let slot = bridge.slot_for(&hello);
    let (tx, mut rx) = mpsc::channel::<serde_json::Value>(OUTBOUND_QUEUE);
    bridge.attach_from(slot.clone(), tx.clone(), browser);

    let outcome = loop {
        tokio::select! {
            inbound = read_frame(&mut reader) => match inbound {
                Ok(Some(raw)) => match parse_extension_frame(&raw) {
                    Ok(frame) => bridge.deliver_from(&slot, frame),
                    // One malformed frame does not kill the channel, but it is
                    // never half-applied either: it is dropped and logged.
                    Err(err) => eprintln!("agentos_cowork_native rejected={}", err.code()),
                },
                Ok(None) => break Ok(()),
                Err(err) => break Err(err),
            },
            Some(frame) = rx.recv() => {
                if let Err(err) = write_frame(&mut writer, &frame).await {
                    break Err(err);
                }
            }
        }
    };
    // Only if this connection is still the live one; a newer bridge may have
    // attached while this one was closing.
    bridge.detach(&tx);
    outcome
}

/// The app's accept loop: one task per bridge connection, on every OS
/// ([`crate::transport::listen`]). Connections of the same profile may overlap
/// (Chrome restarts its native host freely); [`ExtensionBridge::attach_from`]
/// keeps the newest and [`ExtensionBridge::detach`] only forgets its own, so
/// they need no serialising.
pub async fn listen(bridge: std::sync::Arc<ExtensionBridge>) -> Result<(), NativeError> {
    listen_at(bridge, transport::bridge_endpoint()?).await
}

/// [`listen`] on an explicit endpoint.
///
/// The endpoint is a parameter so a test listens on one of its own (D-8): on
/// the real per-user endpoint a test would take over the RUNNING app's bridge
/// connections — and then wait for ever on a Chrome native host that is
/// talking to someone else.
pub async fn listen_at(
    bridge: std::sync::Arc<ExtensionBridge>,
    endpoint: transport::Endpoint,
) -> Result<(), NativeError> {
    transport::listen(endpoint, move |stream| {
        let bridge = bridge.clone();
        tokio::spawn(async move {
            if let Err(err) = serve_connection(&bridge, stream).await {
                eprintln!("agentos_cowork_native connection_closed={err}");
            }
        });
    })
    .await
}

/// Bridge mode: relay Chrome's stdio to the app's endpoint.
///
/// Exits with an error when the app is not running, so Chrome reports a failed
/// native host instead of the extension waiting on a port that nobody holds.
/// The origin is admitted against the release channel's extension ids before
/// any endpoint is touched.
pub async fn run_bridge(origin: &str) -> Result<(), NativeError> {
    let extension_id = admit_origin(origin)?;
    let stream = transport::connect(&transport::bridge_endpoint()?).await?;
    let (mut app_reader, mut app_writer) = tokio::io::split(stream);
    // Introduce first: which browser launched this relay (R-12) and which
    // profile it runs (R-20).
    let launcher = crate::profiles::launcher_user_data_dir();
    let hello = bridge_hello(
        crate::browser_detect::detect(),
        extension_id,
        launcher.as_ref().map(Option::as_deref).map_err(|why| *why),
    );
    write_frame(&mut app_writer, &hello).await?;
    let mut stdin = tokio::io::stdin();
    let mut stdout = tokio::io::stdout();

    loop {
        tokio::select! {
            // Extension → app. Validated here too: the relay must not pass a
            // frame the app would have to re-reject.
            from_chrome = read_frame(&mut stdin) => match from_chrome {
                Ok(Some(raw)) => {
                    match parse_extension_frame(&raw) {
                        Ok(_) => write_frame(&mut app_writer, &raw).await?,
                        Err(err) => eprintln!("agentos_cowork_bridge dropped={}", err.code()),
                    }
                }
                Ok(None) => return Ok(()),
                Err(err) => return Err(err),
            },
            // App → extension.
            from_app = read_frame(&mut app_reader) => match from_app {
                Ok(Some(raw)) => write_frame(&mut stdout, &raw).await?,
                Ok(None) => return Ok(()),
                Err(err) => return Err(err),
            },
        }
    }
}

/// Bridge mode from a synchronous entry point: build a runtime, relay, exit.
///
/// This is what `main` calls when Chrome launched the binary as the native host
/// ([`crate::native::native_host_invocation`]). The app's async runtime belongs
/// to Tauri and this process never starts Tauri — it holds no `HostState`, opens
/// no window and touches no keychain — so it owns a small current-thread runtime
/// of its own. `tokio`'s feature list in `Cargo.toml` already carries
/// `io-std`/`io-util`/`net` for exactly this process.
///
/// The origin is checked inside [`run_bridge`], before any endpoint is touched,
/// so an unpinned extension never reaches the app.
///
/// **The runtime is shut down in the background, never dropped.** tokio's stdin
/// is a blocking read on a helper thread that cannot be cancelled, and Chrome
/// keeps the host's stdin open for as long as the extension's port lives. A
/// normal drop waits for that read, so the relay used to outlive the app it
/// relayed to — Chrome's port stayed "connected" to nobody and the extension
/// never reconnected to the restarted app (G-2, spec
/// `cowork-recording-reliability`). Exiting here closes the port, which is what
/// lets the extension's reconnect run.
pub fn serve_native_host(origin: &str) -> Result<(), NativeError> {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|err| NativeError::Transport(err.kind().to_string()))?;
    let outcome = runtime.block_on(run_bridge(origin));
    runtime.shutdown_background();
    outcome
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Arc;

    fn body(pairs: &[(&str, serde_json::Value)]) -> serde_json::Map<String, serde_json::Value> {
        pairs
            .iter()
            .map(|(k, v)| ((*k).to_string(), v.clone()))
            .collect()
    }

    const EXTENSION_ID: &str = "ljgmklfooocbibfinifilbonbheiopkh";

    /// What every real bridge sends first.
    async fn say_hello<S: tokio::io::AsyncWrite + Unpin>(stream: &mut S, browser: Option<Browser>) {
        write_frame(stream, &bridge_hello(browser, EXTENSION_ID, Ok(None)))
            .await
            .expect("hello");
    }

    /// Drives one side of an in-memory duplex as if it were the extension
    /// (behind a bridge, so it says hello first).
    async fn extension_side(
        mut stream: tokio::io::DuplexStream,
        reply: impl Fn(&ExtensionFrame) -> Vec<serde_json::Value> + Send + 'static,
    ) {
        say_hello(&mut stream, Some(Browser::Chrome)).await;
        while let Ok(Some(raw)) = read_frame(&mut stream).await {
            let id = raw["id"].as_str().unwrap_or_default().to_string();
            let kind = raw["type"].as_str().unwrap_or_default().to_string();
            let frame = ExtensionFrame {
                id,
                kind,
                body: serde_json::Map::new(),
            };
            for out in reply(&frame) {
                if write_frame(&mut stream, &out).await.is_err() {
                    return;
                }
            }
        }
    }

    #[tokio::test]
    async fn a_request_resolves_with_the_matching_done_frame() {
        let bridge = Arc::new(ExtensionBridge::new());
        let (app, ext) = tokio::io::duplex(64 * 1024);
        tokio::spawn(extension_side(ext, |frame| {
            vec![serde_json::json!({
                "v": 1, "id": frame.id, "type": "replay.done",
                "status": "success",
                // AD-1 shape: Chrome's own DownloadItem, for the host to verify
                // and move. A bare name would no longer parse (`jobs::
                // read_download_report`), so the fixture carries the real thing.
                "download": {
                    "id": 42,
                    "path": "/Users/an/Downloads/bang-ke.csv",
                    "bytes": 17,
                },
            })]
        }));
        let serving = {
            let bridge = bridge.clone();
            tokio::spawn(async move { serve_connection(&bridge, app).await })
        };
        // Wait for attach: the accept loop registers the channel first thing.
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }

        let done = bridge
            .request(
                "replay.start",
                body(&[("job_id", serde_json::json!("ej_1"))]),
            )
            .await
            .expect("the extension answered");
        assert_eq!(done.kind, "replay.done");
        assert_eq!(done.str_field("status"), Some("success"));
        assert_eq!(
            done.get("download"),
            Some(&serde_json::json!({
                "id": 42, "path": "/Users/an/Downloads/bang-ke.csv", "bytes": 17,
            })),
            "the body is relayed verbatim — the bridge does not reshape it"
        );
        assert_eq!(bridge.orphan_replies(), 0);
        serving.abort();
    }

    #[tokio::test]
    async fn progress_events_arrive_without_finishing_the_request() {
        let bridge = Arc::new(ExtensionBridge::new());
        let seen = Arc::new(Mutex::new(Vec::<String>::new()));
        {
            let seen = seen.clone();
            bridge.on_progress(Box::new(move |frame| {
                seen.lock()
                    .unwrap()
                    .push(frame.str_field("step").unwrap_or_default().to_string());
            }));
        }
        let (app, ext) = tokio::io::duplex(64 * 1024);
        tokio::spawn(extension_side(ext, |frame| {
            vec![
                serde_json::json!({ "v": 1, "id": frame.id, "type": "replay.event", "step": "navigate" }),
                serde_json::json!({ "v": 1, "id": frame.id, "type": "replay.event", "step": "download" }),
                serde_json::json!({ "v": 1, "id": frame.id, "type": "replay.done", "status": "success" }),
            ]
        }));
        let serving = {
            let bridge = bridge.clone();
            tokio::spawn(async move { serve_connection(&bridge, app).await })
        };
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        let done = bridge.request("replay.start", body(&[])).await.unwrap();
        assert_eq!(done.kind, "replay.done");
        assert_eq!(
            *seen.lock().unwrap(),
            vec!["navigate".to_string(), "download".to_string()]
        );
        serving.abort();
    }

    #[tokio::test]
    async fn an_old_connection_closing_does_not_forget_the_new_one() {
        // RED when `detach` goes back to an unconditional reset. Chrome restarts
        // its native host freely, so the OLD bridge's serve_connection routinely
        // finishes after the NEW one attached: the status card would then say
        // "chưa nối tiện ích" while the extension is connected.
        let bridge = ExtensionBridge::new();
        let (old, _old_rx) = mpsc::channel::<serde_json::Value>(4);
        let (new, _new_rx) = mpsc::channel::<serde_json::Value>(4);
        bridge.attach(old.clone());
        bridge.attach(new.clone());

        bridge.detach(&old);
        assert!(
            bridge.is_connected(),
            "the newest connection is the live one and must survive"
        );

        bridge.detach(&new);
        assert!(!bridge.is_connected(), "the live connection does detach");
    }

    #[tokio::test]
    async fn connect_and_live_disconnect_are_announced_a_stale_detach_is_not() {
        // TD-0599. RED when `attach`/`detach` stop calling the connection sink:
        // the host republishes the device status from it, so without it the
        // status card kept saying "chưa nối tiện ích" after the extension
        // connected (and the reverse after it went away).
        let bridge = ExtensionBridge::new();
        let seen = Arc::new(Mutex::new(Vec::<bool>::new()));
        {
            let seen = seen.clone();
            bridge.on_connection_change(Box::new(move |up| seen.lock().unwrap().push(up)));
        }
        let (old, _old_rx) = mpsc::channel::<serde_json::Value>(4);
        let (new, _new_rx) = mpsc::channel::<serde_json::Value>(4);
        bridge.attach(old.clone());
        bridge.attach(new.clone());
        bridge.detach(&old); // stale: a newer bridge already took over
        bridge.detach(&new);
        assert_eq!(*seen.lock().unwrap(), vec![true, true, false]);
    }

    #[tokio::test]
    async fn a_stale_detach_does_not_drop_the_waiter_of_a_live_job() {
        // RED with the same regression, one level worse: the waiter belongs to a
        // job running on the NEW connection, so clearing it reports a job the
        // extension is still working on as `extension_missing`.
        let bridge = Arc::new(ExtensionBridge::new());
        let (old, _old_rx) = mpsc::channel::<serde_json::Value>(4);
        let (app, ext) = tokio::io::duplex(64 * 1024);
        tokio::spawn(extension_side(ext, |frame| {
            vec![serde_json::json!({
                "v": 1, "id": frame.id, "type": "replay.done", "status": "success",
            })]
        }));
        let serving = {
            let bridge = bridge.clone();
            tokio::spawn(async move { serve_connection(&bridge, app).await })
        };
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        // The previous bridge process finishes closing *now*.
        bridge.detach(&old);

        let done = bridge
            .request("replay.start", body(&[]))
            .await
            .expect("the live connection must still answer");
        assert_eq!(done.str_field("status"), Some("success"));
        serving.abort();
    }

    #[tokio::test]
    async fn a_reply_nobody_asked_for_is_dropped_and_counted() {
        // RED when `deliver` starts trusting an unmatched id: the extension
        // could complete a job the host never dispatched.
        let bridge = ExtensionBridge::new();
        bridge.deliver(ExtensionFrame {
            id: "nm_does_not_exist".into(),
            kind: "replay.done".into(),
            body: serde_json::Map::new(),
        });
        assert_eq!(bridge.orphan_replies(), 1);
    }

    #[tokio::test]
    async fn a_request_without_an_extension_fails_instead_of_hanging() {
        let bridge = ExtensionBridge::new();
        assert!(!bridge.is_connected());
        let err = bridge
            .request("record.start", body(&[]))
            .await
            .expect_err("no extension is connected");
        assert_eq!(err.code(), "native_app_not_running");
    }

    #[tokio::test]
    async fn losing_the_extension_mid_job_fails_the_waiter() {
        let bridge = Arc::new(ExtensionBridge::new());
        let (app, ext) = tokio::io::duplex(1024);
        // The extension connects, then closes without answering.
        tokio::spawn(async move {
            let mut ext = ext;
            say_hello(&mut ext, None).await;
            let _ = read_frame(&mut ext).await;
            drop(ext);
        });
        let serving = {
            let bridge = bridge.clone();
            tokio::spawn(async move { serve_connection(&bridge, app).await })
        };
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        let err = bridge
            .request("replay.start", body(&[]))
            .await
            .expect_err("the extension went away");
        assert_eq!(err.code(), "native_app_not_running");
        serving.abort();
    }

    #[tokio::test]
    async fn ids_are_unique_per_request() {
        let bridge = ExtensionBridge::new();
        let first = bridge.new_id();
        let second = bridge.new_id();
        assert_ne!(first, second);
        assert!(first.starts_with("nm_"));
    }

    #[tokio::test]
    async fn the_hello_names_the_browser_of_the_live_connection() {
        // R-12. RED when serve_connection stops reading the hello, or when
        // connected_browser() still names a browser after its detach.
        let bridge = Arc::new(ExtensionBridge::new());
        assert_eq!(bridge.connected_browser(), None);
        let (app, mut ext) = tokio::io::duplex(1024);
        say_hello(&mut ext, Some(Browser::Edge)).await;
        let serving = {
            let bridge = bridge.clone();
            tokio::spawn(async move { serve_connection(&bridge, app).await })
        };
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        assert_eq!(bridge.connected_browser(), Some(Browser::Edge));
        drop(ext);
        assert_eq!(serving.await.expect("task"), Ok(()));
        assert_eq!(bridge.connected_browser(), None, "gone with its connection");
        // RED when a detach forgets the browser: "Bắt đầu ghi" must reopen Edge.
        assert_eq!(bridge.last_browser(), Some(Browser::Edge));
    }

    #[tokio::test]
    async fn a_connection_without_a_hello_is_closed_and_never_attached() {
        // Fail-loud: the first frame is not `bridge.hello` (missing, out of
        // order behind an extension frame, or the stream ends first).
        let out_of_order = serde_json::json!({
            "v": 1, "id": "nm_1", "type": "record.done", "status": "success",
        });
        for first in [Some(out_of_order), None] {
            let bridge = ExtensionBridge::new();
            let seen = Arc::new(Mutex::new(Vec::<bool>::new()));
            {
                let seen = seen.clone();
                bridge.on_connection_change(Box::new(move |up| seen.lock().unwrap().push(up)));
            }
            let (app, mut ext) = tokio::io::duplex(1024);
            if let Some(frame) = &first {
                write_frame(&mut ext, frame).await.unwrap();
                // A hello that comes second is too late.
                say_hello(&mut ext, Some(Browser::Chrome)).await;
            } else {
                drop(ext);
            }
            // Bounded: the regression under test is a connection that is served.
            let err = tokio::time::timeout(Duration::from_secs(5), serve_connection(&bridge, app))
                .await
                .expect("closed at once, not served")
                .unwrap_err();
            assert_eq!(err.to_string(), "native_frame_invalid:bridge_hello:missing");
            assert!(!bridge.is_connected());
            assert!(
                seen.lock().unwrap().is_empty(),
                "never announced as connected"
            );
            assert_eq!(bridge.orphan_replies(), 0, "the frame was not delivered");
        }
    }

    #[tokio::test]
    async fn the_bridge_relays_over_the_platform_transport() {
        // The end-to-end shape of the two-process design, on the transport it
        // actually uses on this OS: app listener ⇄ socket / named pipe ⇄ frame
        // router, the bridge's side going through `transport::connect` (on
        // Windows that includes the server-SID check).
        //
        // On an endpoint of the test's own (D-8). RED when this goes back to
        // `listen()` / `bridge_endpoint()`: with RAI Cowork open, the test takes
        // over the app's endpoint, and `cargo test` can hang.
        let bridge = Arc::new(ExtensionBridge::new());
        let endpoint = transport::test_endpoint("relay");
        assert_ne!(
            Some(&endpoint),
            transport::bridge_endpoint().ok().as_ref(),
            "never the app's own endpoint"
        );
        let listening = {
            let bridge = bridge.clone();
            let endpoint = endpoint.clone();
            tokio::spawn(async move { listen_at(bridge, endpoint).await })
        };
        let mut stream = None;
        for _ in 0..50 {
            if let Ok(connected) = transport::connect(&endpoint).await {
                stream = Some(connected);
                break;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        let mut stream = stream.expect("the app must be listening");
        // What `run_bridge` sends first: the person's own Chrome (no flag).
        say_hello(&mut stream, Some(Browser::Chrome)).await;
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        assert_eq!(bridge.connected_browser(), Some(Browser::Chrome));

        let request = {
            let bridge = bridge.clone();
            tokio::spawn(async move { bridge.request("record.start", body(&[])).await })
        };
        let raw = read_frame(&mut stream)
            .await
            .expect("read")
            .expect("one frame");
        assert_eq!(raw["type"], serde_json::json!("record.start"));
        write_frame(
            &mut stream,
            &serde_json::json!({
                "v": 1, "id": raw["id"], "type": "record.done",
                "status": "success", "steps": [],
            }),
        )
        .await
        .expect("reply");

        let done = request.await.expect("task").expect("done frame");
        assert_eq!(done.kind, "record.done");
        listening.abort();
        #[cfg(unix)]
        let _ = std::fs::remove_dir_all(endpoint.parent().unwrap());
    }

    const KEY: &str = "3b1f8d2c4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e";

    /// A bridge that knows a profiles root holding [`KEY`].
    fn bridge_with_profiles(label: &str) -> (Arc<ExtensionBridge>, std::path::PathBuf) {
        let root = std::env::temp_dir().join(format!(
            "cowork-bridge-profiles-{label}-{}",
            std::process::id()
        ));
        let store = ProfileStore::new(root.clone());
        store.ensure(KEY).expect("profile dir");
        let bridge = Arc::new(ExtensionBridge::new());
        bridge.set_profiles(store);
        (bridge, root)
    }

    /// Registers one relay connection with `hello`; returns its far end.
    async fn register(
        bridge: &Arc<ExtensionBridge>,
        hello: serde_json::Value,
    ) -> tokio::io::DuplexStream {
        let (app, mut ext) = tokio::io::duplex(64 * 1024);
        let bridge = bridge.clone();
        tokio::spawn(async move { serve_connection(&bridge, app).await });
        write_frame(&mut ext, &hello).await.unwrap();
        ext
    }

    #[tokio::test]
    async fn a_connection_the_host_cannot_place_never_takes_the_default_slot() {
        // RED when an unreadable command line or an unknown --user-data-dir maps to
        // Default (review CW-2): it would evict the person's live connection and a
        // default job would run in some other profile's account.
        let (bridge, _root) = bridge_with_profiles("unplaced");
        let hello = |extra: serde_json::Value| {
            let mut h = bridge_hello(Some(Browser::Chrome), EXTENSION_ID, Ok(None));
            let h_obj = h.as_object_mut().unwrap();
            h_obj.remove("launcher_read");
            h_obj.remove("user_data_dir");
            h_obj.extend(extra.as_object().unwrap().clone());
            h
        };
        let mut own = register(
            &bridge,
            hello(serde_json::json!({ "launcher_read": true, "user_data_dir": null })),
        )
        .await;
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        let _unread = register(
            &bridge,
            hello(serde_json::json!({ "launcher_read": false, "user_data_dir": null })),
        )
        .await;
        let _other = register(
            &bridge,
            hello(
                serde_json::json!({ "launcher_read": true, "user_data_dir": "/tmp/some-chrome" }),
            ),
        )
        .await;
        let _old_build =
            register(&bridge, hello(serde_json::json!({ "user_data_dir": null }))).await;
        // Bounded: RED (not a hang) when the unplaced connections land elsewhere.
        for _ in 0..200 {
            if bridge.is_connected_in(&ProfileSlot::Unidentified) {
                break;
            }
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        tokio::time::sleep(Duration::from_millis(30)).await;
        assert!(
            bridge.is_connected_in(&ProfileSlot::Unidentified),
            "held in the unserved slot"
        );
        // The person's own connection still answers the default job.
        let request = {
            let bridge = bridge.clone();
            tokio::spawn(async move { bridge.request("replay.start", body(&[])).await })
        };
        let raw = tokio::time::timeout(Duration::from_secs(2), read_frame(&mut own))
            .await
            .expect("the default job reached the person's Chrome")
            .expect("read")
            .expect("one frame");
        write_frame(&mut own, &serde_json::json!({ "v": 1, "id": raw["id"], "type": "replay.done", "status": "success" }))
            .await
            .expect("reply");
        assert!(request.await.expect("task").is_ok());
    }

    #[tokio::test]
    async fn a_connection_that_never_says_hello_is_refused_not_served_as_default() {
        let bridge = Arc::new(ExtensionBridge::new());
        let (app, _ext) = tokio::io::duplex(1024);
        // RED (times out here) when a silent connection is served as Default (CW-2).
        let served = tokio::time::timeout(
            HELLO_TIMEOUT + Duration::from_secs(2),
            serve_connection(&bridge, app),
        );
        let err = served.await.expect("refused, not served").unwrap_err();
        assert_eq!(err.to_string(), "native_frame_invalid:bridge_hello:timeout");
        assert!(!bridge.is_connected());
    }

    #[tokio::test]
    async fn a_registered_isolated_profile_is_served_only_by_its_own_connection() {
        // RED when `serve_connection` ignores the hello: the isolated profile's
        // extension would become "the" connection and run the person's jobs —
        // or the person's Chrome would run the row's.
        let (bridge, root) = bridge_with_profiles("isolated");
        let (app, mut ext) = tokio::io::duplex(64 * 1024);
        let serving = {
            let bridge = bridge.clone();
            tokio::spawn(async move { serve_connection(&bridge, app).await })
        };
        let dir = root.join(KEY);
        // An isolated Chrome's relay names Edge here only to prove the point
        // below: an isolated connection never becomes R-12's browser (AD-20).
        let hello = bridge_hello(Some(Browser::Edge), EXTENSION_ID, Ok(Some(dir.as_path())));
        write_frame(&mut ext, &hello).await.unwrap();
        let slot = ProfileSlot::Isolated(KEY.into());
        while !bridge.is_connected_in(&slot) {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        assert!(
            !bridge.is_connected(),
            "the default profile has no extension"
        );
        assert_eq!(
            bridge.last_browser(),
            None,
            "R-12 follows the default profile only"
        );
        let err = bridge.request("replay.start", body(&[])).await.unwrap_err();
        assert_eq!(err.code(), "native_app_not_running");

        let request = {
            let bridge = bridge.clone();
            let slot = slot.clone();
            tokio::spawn(async move { bridge.request_in(&slot, "probe.start", body(&[])).await })
        };
        let raw = read_frame(&mut ext).await.unwrap().unwrap();
        assert_eq!(raw["type"], "probe.start");
        write_frame(
            &mut ext,
            &serde_json::json!({ "v": 1, "id": raw["id"], "type": "probe.done", "status": "ok" }),
        )
        .await
        .unwrap();
        let done = request.await.unwrap().expect("answered by its own profile");
        assert_eq!(done.str_field("status"), Some("ok"));
        serving.abort();
        let _ = std::fs::remove_dir_all(root);
    }

    #[tokio::test]
    async fn another_profiles_extension_cannot_answer_a_job() {
        let bridge = Arc::new(ExtensionBridge::new());
        let slot = ProfileSlot::Isolated(KEY.into());
        let (tx, mut rx) = mpsc::channel::<serde_json::Value>(4);
        bridge.attach_in(slot.clone(), tx);
        let request = {
            let bridge = bridge.clone();
            tokio::spawn(async move { bridge.request_in(&slot, "replay.start", body(&[])).await })
        };
        let sent = rx.recv().await.unwrap();
        // The default profile's extension answers the isolated job's id.
        bridge.deliver_from(
            &ProfileSlot::Default,
            ExtensionFrame {
                id: sent["id"].as_str().unwrap().to_string(),
                kind: "replay.done".into(),
                body: serde_json::Map::new(),
            },
        );
        assert_eq!(bridge.orphan_replies(), 1);
        assert!(!request.is_finished());
        request.abort();
    }

    #[tokio::test]
    async fn a_connection_that_speaks_before_registering_is_refused() {
        let bridge = ExtensionBridge::new();
        let (app, mut ext) = tokio::io::duplex(1024);
        write_frame(
            &mut ext,
            &serde_json::json!({ "v": 1, "id": "x", "type": "replay.done", "status": "success" }),
        )
        .await
        .unwrap();
        let err = serve_connection(&bridge, app).await.unwrap_err();
        assert_eq!(err.to_string(), "native_frame_invalid:bridge_hello:missing");
        assert!(!bridge.is_connected());
    }

    #[tokio::test]
    async fn an_isolated_connection_closing_leaves_the_default_one_alone() {
        let bridge = ExtensionBridge::new();
        let seen = Arc::new(Mutex::new(Vec::<bool>::new()));
        {
            let seen = seen.clone();
            bridge.on_connection_change(Box::new(move |up| seen.lock().unwrap().push(up)));
        }
        let (default, _d) = mpsc::channel::<serde_json::Value>(4);
        let (isolated, _i) = mpsc::channel::<serde_json::Value>(4);
        bridge.attach(default.clone());
        bridge.attach_in(ProfileSlot::Isolated(KEY.into()), isolated.clone());
        bridge.detach(&isolated);
        assert!(bridge.is_connected());
        assert_eq!(
            *seen.lock().unwrap(),
            vec![true],
            "the status card follows the default"
        );
    }
}
