//! The host-owned decision window (`approval`, B-P0-5) outlives its ✕ (TD-1936).
//!
//! The window is declared once in `tauri.conf.json` and every review command
//! (`ipc::approvals_review`, `ipc_write_confirm::write_confirm_review`,
//! `ipc_site_grant::site_grant_review`) only SHOWS it. Closing it — the ✕ on macOS,
//! or the webview's own `getCurrentWindow().close()` after a decision — used to
//! destroy it, so every later question failed `window_missing:approval` until the
//! app restarted. Now a close request on that label is turned into a hide.
//!
//! What the person left unanswered:
//! * a site read grant ("Cho phép đọc trang") is a question only the HOST holds and
//!   the main window waits on — closing answers it "Không" through the same path as
//!   the in-window button (`ipc_site_grant::take` → `answer(.., false)` → `announce`);
//! * a workflow approval or a form-submit confirmation is a SERVER row: it stays
//!   pending and can be reopened from the main window (a ✕ is not a decision to
//!   reject a run or cancel a write on the person's behalf).

use std::sync::Mutex;

use crate::APPROVAL_WINDOW;
use crate::ipc_site_grant::{self, SiteDecided, SitePrompt};

/// What the decision window shows right now (the host emitted it last).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Shown {
    Approval,
    WriteConfirm,
    SiteGrant(SitePrompt),
}

/// Process-wide: the decision window is one.
static SHOWN: Mutex<Option<Shown>> = Mutex::new(None);

/// Called by the review commands right after they emitted `item` to the window.
pub fn showing(item: Shown) {
    *SHOWN.lock().expect("approval window lock poisoned") = Some(item);
}

/// What a close request on one window means.
#[derive(Debug, PartialEq, Eq)]
pub enum CloseOutcome {
    /// Not the decision window: closes as usual.
    NotOurs,
    /// Keep the window, hide it; `declined` = the site question it answered "Không".
    Hide { declined: Option<SiteDecided> },
}

/// The decision, without touching a window (the unit-testable half).
pub fn close_requested(label: &str) -> CloseOutcome {
    if label != APPROVAL_WINDOW {
        return CloseOutcome::NotOurs;
    }
    let shown = SHOWN.lock().expect("approval window lock poisoned").take();
    let declined = match shown {
        // Already answered in the window ⇒ no longer pending ⇒ nothing to say.
        Some(Shown::SiteGrant(prompt)) => ipc_site_grant::take(&prompt.request_id, &prompt.origin)
            .ok()
            .map(|taken| ipc_site_grant::answer(taken, false)),
        _ => None,
    };
    CloseOutcome::Hide { declined }
}

/// The host's window-event hook (`lib.rs`, the builder takes ONE): files dropped on
/// a window go to `ipc_teach::on_window_event`; `CloseRequested` on the decision
/// window ⇒ `prevent_close` + hide, and the main window hears the declined question.
pub fn on_window_event(window: &tauri::Window, event: &tauri::WindowEvent) {
    let tauri::WindowEvent::CloseRequested { api, .. } = event else {
        crate::ipc_teach::on_window_event(window, event);
        return;
    };
    let CloseOutcome::Hide { declined } = close_requested(window.label()) else {
        return;
    };
    api.prevent_close();
    if let Err(err) = window.hide() {
        eprintln!("agentos_cowork_approval_window hide_failed={err}");
    }
    if let Some(decided) = declined
        && let Err(err) = ipc_site_grant::announce(window, &decided)
    {
        eprintln!(
            "agentos_cowork_approval_window announce_failed={}",
            err.code()
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// `SHOWN` is process-wide: these tests take turns.
    static SERIAL: Mutex<()> = Mutex::new(());

    fn serial() -> std::sync::MutexGuard<'static, ()> {
        SERIAL.lock().unwrap_or_else(|e| e.into_inner())
    }

    #[test]
    fn another_window_closes_as_usual_and_keeps_what_is_shown() {
        let _turn = serial();
        showing(Shown::Approval);
        assert_eq!(close_requested(crate::MAIN_WINDOW), CloseOutcome::NotOurs);
        assert_eq!(*SHOWN.lock().unwrap(), Some(Shown::Approval));
    }

    #[test]
    fn closing_an_open_site_question_hides_and_answers_no_once() {
        let _turn = serial();
        let prompt = ipc_site_grant::ask("prq_td1936_x", "https://close.vn").unwrap();
        showing(Shown::SiteGrant(prompt));
        let want = SiteDecided {
            request_id: "prq_td1936_x".into(),
            origin: "https://close.vn".into(),
            granted: false,
        };
        assert_eq!(
            close_requested(APPROVAL_WINDOW),
            CloseOutcome::Hide {
                declined: Some(want)
            }
        );
        // answered: the window's own button now finds nothing, a second ✕ says nothing
        let late = ipc_site_grant::take("prq_td1936_x", "https://close.vn").unwrap_err();
        assert!(
            late.to_string().contains("site_grant_not_pending"),
            "{late}"
        );
        assert_eq!(
            close_requested(APPROVAL_WINDOW),
            CloseOutcome::Hide { declined: None }
        );
    }

    #[test]
    fn closing_after_the_window_answered_only_hides() {
        let _turn = serial();
        let prompt = ipc_site_grant::ask("prq_td1936_done", "https://done.vn").unwrap();
        showing(Shown::SiteGrant(prompt));
        ipc_site_grant::take("prq_td1936_done", "https://done.vn").unwrap(); // "Cho phép"
        assert_eq!(
            close_requested(APPROVAL_WINDOW),
            CloseOutcome::Hide { declined: None }
        );
    }

    #[test]
    fn server_rows_and_an_empty_window_only_hide() {
        let _turn = serial();
        for shown in [Some(Shown::Approval), Some(Shown::WriteConfirm), None] {
            *SHOWN.lock().unwrap() = shown.clone();
            assert_eq!(
                close_requested(APPROVAL_WINDOW),
                CloseOutcome::Hide { declined: None },
                "{shown:?}"
            );
        }
    }
}
