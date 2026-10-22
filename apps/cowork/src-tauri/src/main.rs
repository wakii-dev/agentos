// Hide the console window on Windows release builds; the host is a GUI app and a
// stray console is also where stray output would end up.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    // Two modes, one binary — see the `cowork::native` module docs. Chrome
    // launches THIS executable as the browser extension's native messaging host
    // and passes the calling extension's origin in argv, which no ordinary
    // launch has. That process must do nothing but relay frames between
    // Chrome's stdio and the running app's per-user socket — no window, no
    // token, no network — so it returns here instead of falling through and
    // starting a second copy of the app.
    let args: Vec<String> = std::env::args().collect();
    // `--register-native-host [--machine]` / `--unregister-native-host`: the
    // installer (NSIS hooks), IT and the dev script register the browser
    // bridge through this binary — one writer of the manifest and the registry
    // (spec cowork-windows §Design 3). Exit 3 = needs an elevated re-run.
    if let Some(code) = cowork::native_install::cli(&args) {
        std::process::exit(code);
    }
    if let Some(origin) = cowork::native::native_host_invocation(&args) {
        if let Err(err) = cowork::bridge::serve_native_host(&origin) {
            // Chrome folds a native host's stderr into its own log and treats a
            // non-zero exit as a failed host. That is what the extension needs
            // to see: "tiện ích chưa nối" with a reason beats a port nobody
            // holds. The host NAME is printed because one machine can have
            // several native hosts registered, and a `NativeError` never carries page
            // content or a file path. The FULL error, not just its `code()`:
            // `native_transport` alone hid `pipe_peer_unreadable` /
            // `pipe_foreign_owner` / the I/O kind in the field (AD-19).
            eprintln!(
                "agentos_cowork_bridge host={} exit={err}",
                cowork::native::NATIVE_HOST_NAME,
            );
            std::process::exit(1);
        }
        return;
    }
    cowork::run();
}
