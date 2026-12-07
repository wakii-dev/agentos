//! The notification texts a job's login stop raises (R-6): which portal, which
//! step, which row — with secret-looking parameters never named. Split from
//! `jobs.rs` (size ratchet, §6.2); re-exported there as `jobs::login_notice` /
//! `jobs::record_login_notice` / `jobs::read_notice_code`, so callers are
//! unchanged.

use url::Url;

use super::payload;
use crate::contracts::EdgeJob;

/// The note when a RECORDING stops at a login page (no job, no step yet).
pub fn record_login_notice(system: Option<&str>) -> String {
    match system.map(str::trim).filter(|s| !s.is_empty()) {
        Some(name) => format!("Cần đăng nhập {name}"),
        None => "Cần đăng nhập hệ thống".to_string(),
    }
}

/// A recording's `notice`, passed through only when it is a **code**
/// (`[a-z0-9_:]`, ≤ 64 chars). The window maps codes to its own copy; anything
/// else — free text, a URL, a page title — must not ride into the UI, so it is
/// dropped and logged rather than shown.
pub fn read_notice_code(value: Option<&serde_json::Value>) -> Option<String> {
    let raw = value?.as_str()?;
    let is_code = !raw.is_empty()
        && raw.len() <= 64
        && raw
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_' || c == ':');
    if is_code {
        Some(raw.to_string())
    } else {
        crate::edge::observe("record_stop", "notice_dropped:not_a_code");
        None
    }
}

/// Suffix the server's compiler gives a device step (`<node>__device`,
/// `services/runtime/ai/device_step.py`); the person knows the node, not the suffix.
const DEVICE_STEP_SUFFIX: &str = "__device";

/// Parameter names never echoed into a notice. The server already refuses
/// credentials in `dynamic_params` (`param_invalid`); this is the second lock,
/// because a notification is shown on screen and kept by the OS.
const SECRET_PARAM_HINTS: &[&str] = &[
    "pass",
    "pwd",
    "captcha",
    "otp",
    "token",
    "secret",
    "cookie",
    "credential",
];

/// How many step parameters a notice names, and how long each value may be.
const NOTICE_PARAMS_MAX: usize = 2;
const NOTICE_VALUE_MAX_CHARS: usize = 40;

/// The notification text when a job stops for a login (R-6):
/// "Đăng nhập <portal> để chạy tiếp bước <step> (<param> <value>)".
///
/// The portal is the job's server-owned `origin` host, plus the name the page
/// gave (`system`) when there is one; the step is the job's step id and its
/// fixed parameters (e.g. `mst`), so a person running the same step for ten
/// tax codes knows which one is waiting. Secret-looking keys are never named.
pub fn login_notice(job: &EdgeJob, system: Option<&str>) -> String {
    let (target, step, params) = describe(job, system);
    if params.is_empty() {
        format!("Đăng nhập {target} để chạy tiếp bước {step}")
    } else {
        format!("Đăng nhập {target} để chạy tiếp bước {step} ({params})")
    }
}

/// The note when a job gave up waiting for the person to type a code on the
/// page (`manual_input_required`). The shift is parked, not failed: "Chạy lại"
/// puts it back, and the page asks again.
pub fn manual_input_notice(job: &EdgeJob, system: Option<&str>) -> String {
    let (target, step, params) = describe(job, system);
    let tail = if params.is_empty() {
        String::new()
    } else {
        format!(" ({params})")
    };
    format!(
        "Chưa nhập mã xác nhận trên {target} nên bước {step}{tail} đã dừng. Bấm “Chạy lại” để làm tiếp."
    )
}

/// The note raised the moment the page asks for the code, while the job is
/// still waiting for it. `site` and `step` are what the queue holds for the job.
pub fn waiting_notice(site: Option<&str>, step: &str) -> String {
    match site {
        Some(site) => format!(
            "Cần nhập mã xác nhận trên {site} để chạy tiếp bước {step}. Tab trình duyệt đã được đưa lên trước."
        ),
        None => format!(
            "Cần nhập mã xác nhận để chạy tiếp bước {step}. Tab trình duyệt đã được đưa lên trước."
        ),
    }
}

/// The note when a job could not get the browser: `queue_timeout` (it waited
/// its whole allowance behind other work) or `queue_full`.
pub fn queue_notice(job: &EdgeJob, reason: &str) -> String {
    let (target, step, _) = describe(job, None);
    if reason == crate::job_queue::QUEUE_FULL {
        format!(
            "Máy đang có quá nhiều việc chờ nên bước {step} ({target}) chưa được xếp. Bấm “Chạy lại” sau."
        )
    } else {
        format!(
            "Máy bận quá lâu nên bước {step} ({target}) chưa chạy được. Bấm “Chạy lại” để làm tiếp."
        )
    }
}

/// `(portal, step, parameters)` as a notice names them: the portal is the
/// job's server-owned `origin` host, plus the name the page gave (`system`)
/// when there is one; the step has the compiler's suffix removed.
fn describe(job: &EdgeJob, system: Option<&str>) -> (String, String, String) {
    let host = job
        .payload
        .get(payload::ORIGIN)
        .and_then(|v| v.as_str())
        .and_then(|origin| Url::parse(origin).ok())
        .and_then(|url| url.host_str().map(str::to_string));
    let system = system.map(str::trim).filter(|s| !s.is_empty());
    let target = match (system, host) {
        (Some(name), Some(host)) if name != host => format!("{name} ({host})"),
        (Some(name), _) => name.to_string(),
        (None, Some(host)) => host,
        (None, None) => "hệ thống".to_string(),
    };
    let raw_step = job.step_id.as_str();
    let step = raw_step
        .strip_suffix(DEVICE_STEP_SUFFIX)
        .unwrap_or(raw_step)
        .to_string();
    (target, step, notice_params(job))
}

/// `mst 0101234567, ky 2026-09` — the job's scalar parameters a person may
/// recognise, bounded, with secret-looking keys skipped.
fn notice_params(job: &EdgeJob) -> String {
    let Some(params) = job
        .payload
        .get(payload::DYNAMIC_PARAMS)
        .and_then(|v| v.as_object())
    else {
        return String::new();
    };
    params
        .iter()
        .filter(|(key, _)| {
            let key = key.to_ascii_lowercase();
            key != "pin" && !SECRET_PARAM_HINTS.iter().any(|hint| key.contains(hint))
        })
        .filter_map(|(key, value)| {
            let value = value.as_str()?.trim();
            let clean = !value.is_empty()
                && value.chars().count() <= NOTICE_VALUE_MAX_CHARS
                && !value.chars().any(char::is_control);
            clean.then(|| format!("{key} {value}"))
        })
        .take(NOTICE_PARAMS_MAX)
        .collect::<Vec<_>>()
        .join(", ")
}
