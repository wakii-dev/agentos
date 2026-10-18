//! The loop that keeps this machine attached, and reports what it did.
//!
//! One task, started once the machine is linked ([`spawn`]). It connects,
//! proves possession of the device key, applies the policy pack the gateway
//! hands over, then serves frames until the socket drops — and reconnects with
//! [`crate::edge::backoff_delay`], except when the gateway *rejected* the
//! device, where retrying is pointless until something changes.
//!
//! Two user-visible behaviours live here:
//!
//! * **"Cần đăng nhập …"** — a job that degrades with `login_required` raises an
//!   OS notification and a webview event, because the window is usually in the
//!   background when a shift stops for a login (DE O-4).
//! * **The online dot** — the status card reads
//!   [`crate::runtime::DeviceRuntime::status`], which this loop keeps current.

use std::sync::atomic::{AtomicBool, Ordering};

use tauri::{Emitter as _, Manager as _};
use tauri_plugin_notification::NotificationExt as _;

use crate::contracts::EdgeFrame;
use crate::edge::{self, EdgeError};
use crate::runtime::{self, ChannelAction};
use crate::{HostState, MAIN_WINDOW};

/// Event name carrying device status changes to the webview.
pub const DEVICE_EVENT: &str = "cowork://device";

/// Event name carrying a "a shift is waiting for you" notice.
pub const NOTICE_EVENT: &str = "cowork://notice";

/// Set while a supervisor task is running, so pressing "Liên kết máy này" twice
/// does not start two channels competing for the same lease.
static RUNNING: AtomicBool = AtomicBool::new(false);

/// Starts the channel task if one is not already running.
pub fn spawn(app: tauri::AppHandle) {
    if RUNNING.swap(true, Ordering::AcqRel) {
        return;
    }
    tauri::async_runtime::spawn(async move {
        supervise(app).await;
        RUNNING.store(false, Ordering::Release);
    });
}

/// `true` when the channel task is attached (or trying to be).
pub fn is_running() -> bool {
    RUNNING.load(Ordering::Acquire)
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

/// Connect → handshake → serve → reconnect, until the device is unlinked or
/// rejected.
async fn supervise(app: tauri::AppHandle) {
    let mut attempt = 0u32;
    loop {
        let state = app.state::<HostState>();
        let Some(link) = state.device().link() else {
            // Unlinked while we were waiting: nothing to attach to.
            return;
        };
        match attach_once(&app, &link).await {
            Ok(()) => {
                // A clean close: the gateway is cycling, come back promptly.
                attempt = 0;
            }
            Err(err) => {
                edge::observe("channel_closed", err.code());
                app.state::<HostState>()
                    .device()
                    .set_error(Some(err.code().to_string()));
                if !runtime::should_retry(&err) {
                    app.state::<HostState>().device().set_online(false);
                    publish(&app);
                    edge::observe("channel_abandoned", err.code());
                    return;
                }
                attempt = attempt.saturating_add(1);
            }
        }
        app.state::<HostState>().device().set_online(false);
        publish(&app);
        tokio::time::sleep(edge::backoff_delay(attempt)).await;
    }
}

/// One connection, from dial to drop.
async fn attach_once(
    app: &tauri::AppHandle,
    link: &crate::device::DeviceLink,
) -> Result<(), EdgeError> {
    let state = app.state::<HostState>();
    let key = state
        .device()
        .key()
        .map_err(|e| EdgeError::Handshake(e.code().to_string()))?;

    let mut socket =
        edge::connect(state.core(), &link.gateway_url, link.credential.expose()).await?;

    let mut seq = state.device().seq();
    let hello = edge::handshake(&mut socket, &key, &mut seq).await?;
    state.device().resume_from(seq.last_out);
    state.device().set_online(true);
    state.device().set_error(None);
    edge::observe("attached", hello.lease_id.as_str());

    // The pack that came with the hello. `None` means no valid policy, which
    // denies every job — applied as-is rather than treated as "no restriction".
    if let Some(pack) = hello.policy_pack.as_ref() {
        apply_pack(app, pack);
    }
    publish(app);

    let mut beat = tokio::time::interval(edge::HEARTBEAT_PERIOD);
    beat.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);

    loop {
        tokio::select! {
            _ = beat.tick() => {
                let in_flight = app.state::<HostState>().device().status().jobs_in_flight;
                edge::send_frame(&mut socket, &edge::heartbeat_frame(in_flight)).await?;
            }
            inbound = edge::next_frame(&mut socket) => {
                let Some(frame) = inbound? else { return Ok(()) };
                if handle(app, &mut socket, frame).await? {
                    return Ok(());
                }
            }
        }
    }
}

/// Verifies and installs a pack, reporting the outcome. Returns nothing: a pack
/// that fails verification leaves the previous one in force, and with none in
/// force every job is denied.
fn apply_pack(app: &tauri::AppHandle, pack: &crate::contracts::PolicyPack) {
    let state = app.state::<HostState>();
    let raw = match serde_json::to_value(pack) {
        Ok(raw) => raw,
        Err(err) => {
            edge::observe("policy_unreadable", &err.to_string());
            return;
        }
    };
    match state
        .device()
        .apply_policy(&raw, state.subject().as_deref())
    {
        Ok(version) => edge::observe("policy_applied", &version.to_string()),
        Err(err) => {
            edge::observe("policy_rejected", err.code());
            state.device().set_error(Some(err.to_string()));
        }
    }
}

/// Handles one frame. `Ok(true)` means "stop this connection".
async fn handle(
    app: &tauri::AppHandle,
    socket: &mut reqwest_websocket::WebSocket,
    frame: EdgeFrame,
) -> Result<bool, EdgeError> {
    let state = app.state::<HostState>();
    // Acknowledge what we durably took, so the gateway can retire its outbox
    // entry; a duplicate is acked too (the gateway's copy is what is stale).
    let action = runtime::classify(state.device(), &frame);
    if let Some(seq) = frame_seq(&frame) {
        edge::send_frame(socket, &edge::ack_frame(seq, None)).await?;
    }

    match action {
        ChannelAction::Ignore(reason) => {
            edge::observe("frame_ignored", reason);
            Ok(false)
        }
        ChannelAction::Revoked => {
            edge::observe("revoked", "gateway");
            state.device().revoke();
            publish(app);
            // The socket is closed by the gateway right after this frame; stop
            // the loop so nothing else is attempted with a dead credential.
            Ok(true)
        }
        ChannelAction::Policy(_) => {
            if let EdgeFrame::PolicyPack(pack) = &frame {
                apply_pack(app, &pack.policy_pack);
                publish(app);
            }
            Ok(false)
        }
        ChannelAction::Approval { job_id, approved } => {
            edge::observe(
                "approval_result",
                &format!(
                    "{job_id}:{}",
                    if approved { "approved" } else { "rejected" }
                ),
            );
            Ok(false)
        }
        ChannelAction::Run(job) => {
            let report = runtime::execute(state.device(), state.core(), &job).await;
            if let Some(text) = report.notice.as_deref() {
                notify(
                    app,
                    text,
                    report.job.job_id.as_str(),
                    report.job.degrade_reason.as_deref(),
                );
            }
            let seq = state.device().next_out();
            edge::send_frame(socket, &edge::job_frame(seq, &report.job)?).await?;
            publish(app);
            Ok(false)
        }
    }
}

/// The frame's sequence, when it has one.
fn frame_seq(frame: &EdgeFrame) -> Option<u64> {
    match frame {
        EdgeFrame::Job(job) => Some(job.seq.0),
        EdgeFrame::PolicyPack(pack) => Some(pack.seq.0),
        EdgeFrame::ApprovalResult(result) => Some(result.seq.0),
        _ => None,
    }
}

/// Starts the native-messaging listener, so the browser extension can attach.
pub fn spawn_bridge(app: tauri::AppHandle) {
    let bridge = app.state::<HostState>().device().bridge();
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

    #[test]
    fn the_supervisor_starts_at_most_once() {
        // RED when the guard is dropped: two channels would compete for one
        // lease, and the gateway would see the device flapping.
        assert!(!is_running());
        assert!(!RUNNING.swap(true, Ordering::AcqRel));
        assert!(RUNNING.swap(true, Ordering::AcqRel), "already running");
        RUNNING.store(false, Ordering::Release);
        assert!(!is_running());
    }

    #[test]
    fn only_sequenced_frames_are_acknowledged() {
        let frame = |value: serde_json::Value| edge::parse_frame(&value.to_string()).unwrap();
        assert_eq!(
            frame_seq(&frame(serde_json::json!({
                "v": 1, "t": "policy_pack", "seq": 9,
                "policy_pack": {
                    "policy_version": 1, "issued_at": "2026-10-17T00:00:00Z",
                    "expires_at": "2026-12-31T00:00:00Z", "tenant_id": "t",
                    "scope": {}, "grants": [], "allowlist": { "origins": [], "apps": [] },
                    "max_level": 1, "approval": { "write_effects": "ask" }, "rules": [],
                    "signature": { "alg": "Ed25519", "kid": "k", "sig": "s" }
                }
            }))),
            Some(9)
        );
        assert_eq!(
            frame_seq(&frame(serde_json::json!({ "v": 1, "t": "heartbeat" }))),
            None
        );
        assert_eq!(
            frame_seq(&frame(serde_json::json!({
                "v": 1, "t": "revoke", "device_id": "dev_7c4ab9e1", "kid": "k"
            }))),
            None
        );
    }
}
