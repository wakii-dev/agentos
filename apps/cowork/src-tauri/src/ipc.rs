//! The IPC surface the webview may reach — and the one it may never reach.
//!
//! B-P0-5 (SDD ch.4 §4.3/§4.7): the main window renders markdown that comes from
//! the knowledge base, the notebook, A2A and MCP. One `<img onerror=…>` in that
//! markdown must not be able to approve a write effect. So approval is **not an
//! IPC command at all**: it lives in a host-owned native window. `approve_task`
//! and `run_taught_action` are listed in [`FORBIDDEN_IPC_COMMANDS`] so the
//! omission is asserted by a test instead of relying on someone remembering it.
//!
//! The commands of the full shell (`device_pair_begin`, `device_pair_complete`,
//! `grant_pick_dir`, `list_grants`, `list_jobs`, `open_external`) arrive with T-8;
//! this skeleton carries only `device_status`, and it fails loud rather than
//! answering with a plausible-looking placebo.

use std::fmt;

use serde::{Serialize, Serializer};

/// Commands registered with `tauri::generate_handler!`, in the same order.
///
/// Mirrors the build-time allowlist in `build.rs`
/// (`AppManifest::commands`), which is what generates the `allow-…` permission
/// each capability has to name. `tests/ipc_surface.rs` fails when the two drift.
pub const IPC_COMMANDS: &[&str] = &["device_status"];

/// Commands that must never exist on the IPC surface (B-P0-5).
pub const FORBIDDEN_IPC_COMMANDS: &[&str] = &["approve_task", "run_taught_action"];

/// Read-only view of the device link, for the status card in the main window.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct DeviceStatus {
    /// `true` once the device is enrolled (T-8 + ADR-0066 `POST /devices/enroll`).
    pub linked: bool,
    /// Version of the signed policy pack currently applied, if any.
    pub policy_version: Option<u32>,
    /// Whether this build can run local effects at all. Mobile is a UI-only mode
    /// (ADR-0059 §1), so the UI hides "run on this machine" when it is `false`.
    pub local_runtime: bool,
}

/// Errors an IPC command may return. Serialized as a stable string so the
/// frontend can branch on the code without parsing prose.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum IpcError {
    /// The command exists in the surface but its implementation lands later.
    /// Fail-loud on purpose: a skeleton that answers `linked: false` would read
    /// as "not linked" instead of "not built yet".
    #[error("not_implemented:{task}")]
    NotImplemented {
        /// Task that implements it, e.g. `T-8`.
        task: &'static str,
    },
}

impl Serialize for IpcError {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(&self.to_string())
    }
}

impl IpcError {
    /// Machine-readable code, without the detail suffix.
    pub fn code(&self) -> &'static str {
        match self {
            Self::NotImplemented { .. } => "not_implemented",
        }
    }
}

/// Non-`tauri` view of the command body, so the logic is testable without a
/// webview. The `#[tauri::command]` wrapper below is the only Tauri-aware part.
pub fn device_status_impl() -> Result<DeviceStatus, IpcError> {
    Err(IpcError::NotImplemented { task: "T-8" })
}

/// `device_status` — read-only. Never mutates, never approves.
#[tauri::command]
pub fn device_status() -> Result<DeviceStatus, IpcError> {
    device_status_impl()
}

/// Rendered in the window title / logs; keeps the product name in one place.
pub struct ProductName;

impl fmt::Display for ProductName {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("RAI Cowork")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn device_status_fails_loud_instead_of_faking_a_link() {
        let err = device_status_impl().expect_err("skeleton must not answer");
        assert_eq!(err.code(), "not_implemented");
        assert_eq!(err.to_string(), "not_implemented:T-8");
    }

    #[test]
    fn ipc_error_serializes_as_a_stable_string() {
        let json = serde_json::to_string(&IpcError::NotImplemented { task: "T-8" })
            .expect("IpcError must serialize for the IPC boundary");
        assert_eq!(json, "\"not_implemented:T-8\"");
    }

    #[test]
    fn device_status_payload_shape_is_snake_case_json() {
        let json = serde_json::to_string(&DeviceStatus {
            linked: false,
            policy_version: None,
            local_runtime: true,
        })
        .expect("DeviceStatus must serialize");
        assert_eq!(
            json,
            r#"{"linked":false,"policy_version":null,"local_runtime":true}"#
        );
    }
}
