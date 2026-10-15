//! RAI Cowork host — Tauri 2 shell (ADR-0059).
//!
//! What this skeleton establishes, so T-8/T-9/T-43 only have to fill it in:
//!
//! * **Strict CSP + per-window capability + `withGlobalTauri = false`** in
//!   `tauri.conf.json`, asserted by `tests/ipc_surface.rs`.
//! * **No approval command on the IPC surface** — see [`ipc`].
//! * **`rai-cowork://` deep link** registered for pairing (ADR-0066 §3).
//!
//! Deliberately *not* here yet: the WSS edge client, the policy enforcer,
//! directory grants, desktop automation and the native-messaging host. They are
//! separate crates under `apps/cowork/crates/` (SDD ch.4 §4.11) and adding empty
//! shells for them now would be scaffolding without a consumer.

pub mod ipc;

pub use ipc::{DeviceStatus, FORBIDDEN_IPC_COMMANDS, IPC_COMMANDS, IpcError};

/// Starts the host. `mobile_entry_point` is what lets the same `run()` serve the
/// iOS/Android UI-only mode (ADR-0059 §1) without a second entry point.
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_deep_link::init())
        .invoke_handler(tauri::generate_handler![ipc::device_status])
        .run(tauri::generate_context!())
        .expect("RAI Cowork host failed to start");
}
