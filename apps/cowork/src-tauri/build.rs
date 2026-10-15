//! Build script for the RAI Cowork host.
//!
//! `AppManifest::commands` is what makes the IPC surface a *compile-time* fact: a
//! command that is not in this list has no `allow-…` permission to grant, so no
//! capability can reach it (ADR-0059 §5, verified against tauri-build 2.7.3
//! `src/acl.rs::AppManifest::commands`). The webview therefore cannot gain an
//! approval command by accident — B-P0-5 is closed by the build, not by a runtime
//! check that someone can forget.
//!
//! Keep this list in sync with `cowork::ipc::IPC_COMMANDS`; `tests/ipc_surface.rs`
//! fails when they drift.
fn main() {
    let attributes = tauri_build::Attributes::new()
        .app_manifest(tauri_build::AppManifest::new().commands(&["device_status"]));
    tauri_build::try_build(attributes).expect("tauri-build failed: see tauri.conf.json");
}
