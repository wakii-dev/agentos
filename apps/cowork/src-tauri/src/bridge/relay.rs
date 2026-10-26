//! Bridge mode — the relay process Chrome launches (split from `bridge.rs`
//! for the size budget, §6.2, when R-18 added chunk routing there). Re-exported
//! as `crate::bridge::{run_bridge, serve_native_host}`.

use crate::native::{
    NativeError, admit_origin, bridge_hello, parse_extension_frame, read_frame, write_frame,
};
use crate::transport;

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
