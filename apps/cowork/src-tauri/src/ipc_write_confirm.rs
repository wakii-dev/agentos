//! Form-submit confirmations on this machine (spec mcp-enablement R-13), on the
//! same B-P0-5 footing as workflow approvals (`crate::ipc`):
//!
//! * the main window may LIST the pending ones and ask the host to OPEN its
//!   decision window for one ([`write_confirm_review`]) — only an id crosses;
//! * the row the person decides on is fetched by the host and emitted to the
//!   host-owned `approval` window ([`WRITE_REVIEW_EVENT`]);
//! * the decision ([`write_confirm_decide_native`]) is granted to that window
//!   only (`capabilities/approval.json`) and re-checked by label.
//!
//! Contract: `GET /devices/write-confirmations?status=…` → `{items: [...]}`,
//! `POST /devices/write-confirmations/{id}/decide {decision, standing, reason}`.

use tauri::{Emitter as _, Manager as _};

use crate::http::safe_id;
use crate::ipc::{IpcError, assert_decision_window, validate_state};
use crate::{APPROVAL_WINDOW, HostState};

/// Host → decision window: the write-confirmation row, fetched by the host.
pub const WRITE_REVIEW_EVENT: &str = "cowork://review-write";

/// `status` values `GET /devices/write-confirmations` accepts.
const LIST_STATES: &[&str] = &["pending", "all"];

/// `decision` values `POST …/decide` accepts.
const DECISIONS: &[&str] = &["confirm", "cancel"];

/// `reason` cap (`DeviceWriteConfirmationDecision.reason.maxLength`).
const MAX_REASON_CHARS: usize = 500;

/// `write_confirms_list` — read-only.
#[tauri::command]
pub async fn write_confirms_list(
    state: tauri::State<'_, HostState>,
    status: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let status = validate_state(status.as_deref(), LIST_STATES)?;
    let bearer = state.bearer().await?;
    let mut request = state.core().request(
        reqwest::Method::GET,
        &["devices", "write-confirmations"],
        &bearer,
        &[],
    )?;
    if let Some(filter) = status.as_deref() {
        request = request.query(&[("status", filter)]);
    }
    Ok(state.core().json("write_confirms.list", request).await?)
}

/// `write_confirm_review` — open the host-owned decision window for one
/// pending confirmation. The caller supplies only the id.
#[tauri::command]
pub async fn write_confirm_review(
    app: tauri::AppHandle,
    state: tauri::State<'_, HostState>,
    confirmation_id: String,
) -> Result<(), IpcError> {
    let confirmation_id = safe_id("confirmation_id", &confirmation_id)?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::GET,
            &["devices", "write-confirmations"],
            &bearer,
            &[],
        )?
        .query(&[("status", "pending")]);
    let body = state.core().json("write_confirms.review", request).await?;
    let row = find_confirmation(&body, &confirmation_id).ok_or_else(|| {
        IpcError::InvalidRequest(format!("confirmation_not_pending:{confirmation_id}"))
    })?;

    let window = app
        .get_webview_window(APPROVAL_WINDOW)
        .ok_or_else(|| IpcError::Host(format!("window_missing:{APPROVAL_WINDOW}")))?;
    app.emit_to(APPROVAL_WINDOW, WRITE_REVIEW_EVENT, row)
        .map_err(|e| IpcError::Host(format!("emit:{e}")))?;
    crate::ipc::approval_window::showing(crate::ipc::approval_window::Shown::WriteConfirm);
    window
        .show()
        .and_then(|()| window.set_focus())
        .map_err(|e| IpcError::Host(format!("window_show:{e}")))?;
    Ok(())
}

/// Picks one PENDING row out of a `{items: [...]}` body by id.
pub fn find_confirmation(body: &serde_json::Value, id: &str) -> Option<serde_json::Value> {
    body.get("items")?
        .as_array()?
        .iter()
        .find(|row| {
            row.get("confirmation_id").and_then(|v| v.as_str()) == Some(id)
                && row.get("status").and_then(|v| v.as_str()) == Some("pending")
        })
        .cloned()
}

/// The decide body, validated: a known decision, `standing` only with
/// `confirm`, a bounded reason.
pub fn decision_body(
    decision: &str,
    standing: bool,
    reason: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let decision = validate_state(Some(decision), DECISIONS)?
        .ok_or_else(|| IpcError::InvalidRequest("decision_missing".into()))?;
    if standing && decision != "confirm" {
        return Err(IpcError::InvalidRequest("standing_without_confirm".into()));
    }
    let reason = reason
        .map(|r| r.trim().chars().take(MAX_REASON_CHARS).collect::<String>())
        .filter(|r| !r.is_empty());
    Ok(serde_json::json!({ "decision": decision, "standing": standing, "reason": reason }))
}

/// `write_confirm_decide_native` — `POST /devices/write-confirmations/{id}/decide`.
///
/// Reachable only from the host-owned `approval` window: by capability and,
/// as a second lock, by [`assert_decision_window`].
#[tauri::command]
pub async fn write_confirm_decide_native(
    window: tauri::Window,
    state: tauri::State<'_, HostState>,
    confirmation_id: String,
    decision: String,
    standing: bool,
    reason: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    assert_decision_window(window.label())?;
    let confirmation_id = safe_id("confirmation_id", &confirmation_id)?;
    let body = decision_body(&decision, standing, reason)?;
    let bearer = state.bearer().await?;
    let request = state
        .core()
        .request(
            reqwest::Method::POST,
            &["devices", "write-confirmations", &confirmation_id, "decide"],
            &bearer,
            &[],
        )?
        .json(&body);
    Ok(state.core().json("write_confirms.decide", request).await?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_pending_row_with_that_id_is_shown_for_decision() {
        let body = serde_json::json!({ "items": [
            { "confirmation_id": "dwc_0000000a", "status": "confirmed" },
            { "confirmation_id": "dwc_0000000b", "status": "pending", "summary": {} },
        ]});
        assert!(find_confirmation(&body, "dwc_0000000a").is_none());
        assert_eq!(
            find_confirmation(&body, "dwc_0000000b").unwrap()["confirmation_id"],
            "dwc_0000000b"
        );
        assert!(find_confirmation(&serde_json::json!([]), "dwc_0000000b").is_none());
    }

    #[test]
    fn the_decide_body_is_closed() {
        assert_eq!(
            decision_body("confirm", true, Some("  ok  ".into())).unwrap(),
            serde_json::json!({ "decision": "confirm", "standing": true, "reason": "ok" })
        );
        assert_eq!(
            decision_body("cancel", false, Some("   ".into())).unwrap()["reason"],
            serde_json::Value::Null
        );
        assert_eq!(
            decision_body("approved", false, None).unwrap_err().code(),
            "invalid_request"
        );
        assert_eq!(
            decision_body("cancel", true, None).unwrap_err().code(),
            "invalid_request",
            "a standing approval can only come with a confirm"
        );
        let long = "x".repeat(MAX_REASON_CHARS + 50);
        let reason = decision_body("cancel", false, Some(long)).unwrap()["reason"]
            .as_str()
            .unwrap()
            .chars()
            .count();
        assert_eq!(reason, MAX_REASON_CHARS);
    }
}
