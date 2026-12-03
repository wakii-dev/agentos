//! The Tauri plugins this host registers, in the order that matters.
//!
//! Kept out of `lib.rs::run` so the registration order — single-instance
//! FIRST — is one readable list (spec `cowork-windows` R-6, T-9).

#[cfg(desktop)]
use tauri::Manager as _;
use tauri::Runtime;

#[cfg(desktop)]
use crate::MAIN_WINDOW;

/// Registers every plugin on `builder`.
pub fn register<R: Runtime>(builder: tauri::Builder<R>) -> tauri::Builder<R> {
    // One app process per user. Windows and Linux deliver a `rai-cowork://`
    // link by starting a NEW process; this plugin hands that process's argv to
    // the running one (to the deep-link plugin first, feature `deep-link`) and
    // ends it before it builds a window. It must be registered before any other
    // plugin (tauri.app/plugin/deep-linking). The bridge process Chrome starts
    // never gets here: `main.rs` returns before `run()`.
    #[cfg(desktop)]
    let builder = builder.plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
        if let Some(main) = app.get_webview_window(MAIN_WINDOW) {
            let _ = main.unminimize();
            let _ = main.show();
            let _ = main.set_focus();
        }
    }));
    let builder = builder
        .plugin(tauri_plugin_deep_link::init())
        // Login happens in the system browser, not in a webview (ADR-0059 §1).
        .plugin(tauri_plugin_opener::init())
        // Both plugins are used by the HOST only — no capability grants them to
        // a window (asserted by `tests/ipc_surface.rs`). The dialog is how a
        // file enters the app without the webview naming a path; the
        // notification is how "cần đăng nhập …" reaches someone whose window is
        // in the background.
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init());

    // The updater replaces an installed bundle, which only exists on desktop;
    // mobile is a UI-only mode and updates through its store (ADR-0059 §1).
    #[cfg(desktop)]
    let builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
    builder
}
