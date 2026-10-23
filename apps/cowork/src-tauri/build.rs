//! Build script for the RAI Cowork host.
//!
//! `AppManifest::commands` is what makes the IPC surface a *compile-time* fact: a
//! command that is not in this list has no `allow-…` permission to grant, so no
//! capability can reach it (ADR-0059 §5, verified against tauri-build 2.7.3
//! `src/acl.rs::AppManifest::commands`). The webview therefore cannot gain a
//! decision command by accident — B-P0-5 is closed by the build, not by a runtime
//! check that someone can forget.
//!
//! Keep this list in sync with `cowork::ipc::IPC_COMMANDS`; `tests/ipc_surface.rs`
//! fails when they drift. Which window may call which of them is decided by
//! `capabilities/{main,approval}.json`, asserted by the same test.
fn main() {
    let attributes =
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(&[
            "device_status",
            "device_link",
            "device_unlink",
            "device_jobs_waiting",
            "device_job_retry",
            "record_start",
            "record_stop",
            "record_save",
            "record_request_take",
            "portal_open",
            "teach_pick_files",
            "teach_start",
            "teach_attach",
            "teach_attach_sample",
            "teach_delete_sample",
            "teach_send",
            "teach_undo",
            "teach_workers",
            "teach_activate",
            "teach_propose",
            "teach_trial",
            "artifact_download_url",
            "teach_sessions_mine",
            "teach_session_get",
            "teach_events_subscribe",
            "teach_open_take",
            "teach_step_recordings",
            "recording_steps_get",
            "test_replay_start",
            "test_replay_get",
            "run_summary_get",
            "profile_delete",
            "auth_providers",
            "auth_login",
            "auth_status",
            "auth_sign_out",
            "chat_send",
            "runs_subscribe",
            "approvals_list",
            "approvals_review",
            "approvals_decide_native",
            "write_confirms_list",
            "write_confirm_review",
            "write_confirm_decide_native",
            "update_status",
            "update_install",
            "update_relaunch",
        ]));
    tauri_build::try_build(attributes).expect("tauri-build failed: see tauri.conf.json");
}
