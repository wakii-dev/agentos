//! Where a browser job may go (spec cowork-sheet-row-enrich H9) — the enforcer's
//! origin check, split from `enforcer.rs` for its size budget.
//!
//! Two rules on top of "`payload.origin` is on the allowlist":
//!
//! * **Every replayed `navigate`** is checked, not only `payload.origin`. A row
//!   of a spreadsheet decides the URL a read job opens, so the origin the server
//!   named is not proof of where the browser will actually go. The URL is
//!   resolved the way the extension resolves it (`${X}` from `dynamic_params`,
//!   `steps.ts::resolveValue`); only the steps after the login marker count,
//!   because those before it are the person's own sign-in and are never replayed
//!   (`steps.ts::replayStartIndex`). A URL that is not http(s) once resolved, or
//!   names a parameter the job does not carry, is a miss — never skipped.
//! * **`allowlist.read_origins`** — sites the machine's owner allowed Cowork to
//!   READ (`POST /devices/site-grants`) — count only for a job whose web effect
//!   is read. That is the server's classification (`payload.effect == "read"`,
//!   H2), AND the steps this host is about to run must agree with it (nothing
//!   typed or selected, nothing submitted, something read or saved), AND the job
//!   carries no write confirmation. It is NOT `JobRequest::effect()`: that is
//!   `Write` whenever `download_dir` is set, which every page-capture job has, and
//!   the folder write keeps going through the grants as before.

use url::Url;

use crate::contracts::{EdgeJob, EdgeJobKind, PolicyPack};
use crate::enforcer::JobRequest;
use crate::jobs::payload;

/// Payload key: the recording's web effect as the server classified it (H2).
pub const EFFECT: &str = "effect";
/// The one [`EFFECT`] value that lets `allowlist.read_origins` count.
pub const READ_EFFECT: &str = "read";
/// Steps up to this marker are the sign-in; the replay starts after it.
const LOGIN_PHASE_END: &str = "__login_phase_end";
/// H2: steps that type or choose something make a recording a write.
const FILLING_ACTIONS: &[&str] = &["input", "select"];
/// H2: a read recording produces at least one of these.
const ARTIFACT_ACTIONS: &[&str] = &["download", "read_text", "capture_page"];

/// What a browser job's steps say about where it goes.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct WebScope {
    /// `true` only when [`allowlist.read_origins`](PolicyPack) may count.
    pub read: bool,
    /// Origin of every replayed `navigate`, in step order; `None` = not an
    /// http(s) URL once resolved (or a `${X}` the job does not carry).
    pub navigates: Vec<Option<String>>,
}

/// The [`WebScope`] of a replaying job; empty for every other kind.
pub fn scope_of(job: &EdgeJob) -> WebScope {
    if !matches!(job.kind, EdgeJobKind::ReplayWeb | EdgeJobKind::ReplayTest) {
        return WebScope::default();
    }
    let steps = replayed_steps(job);
    let params = job
        .payload
        .get(payload::DYNAMIC_PARAMS)
        .and_then(|v| v.as_object());
    let navigates = steps
        .iter()
        // A popup (`new_page`) is a page the job opens: where it lands is
        // checked like any navigation, and the extension drives it only on an
        // origin one of these steps names (`steps.ts::allowedPageOrigins`).
        .filter(|step| matches!(action(step), Some("navigate" | "new_page")))
        .map(|step| {
            let raw = step.get("url").and_then(|v| v.as_str()).unwrap_or_default();
            resolve(raw, params).and_then(|url| web_origin(&url))
        })
        .collect();
    let claimed = job.payload.get(EFFECT).and_then(|v| v.as_str()) == Some(READ_EFFECT);
    let unconfirmed = !job.payload.contains_key(crate::write_confirm::CONFIRM);
    WebScope {
        read: claimed && unconfirmed && steps_read(&steps),
        navigates,
    }
}

/// The browser-origin check of [`crate::enforcer::decide`]: the job's origin
/// and every replayed navigate must be allowed (see the module doc).
pub fn allowed(pack: &PolicyPack, origin: &str, request: &JobRequest) -> bool {
    let read = request.web.read;
    origin_allowed_for(pack, origin, read)
        && request.web.navigates.iter().all(|navigate| {
            navigate
                .as_deref()
                .is_some_and(|o| origin_allowed_for(pack, o, read))
        })
}

/// `origin` ∈ `allowlist.origins`, or ∈ `allowlist.read_origins` when `read`.
pub fn origin_allowed_for(pack: &PolicyPack, origin: &str, read: bool) -> bool {
    let read_listed = || {
        pack.allowlist
            .read_origins
            .iter()
            .any(|allowed| same_origin(allowed.as_str(), origin))
    };
    origin_allowed(pack, origin) || (read && read_listed())
}

/// `true` when `origin` is on the pack's general origin allowlist.
///
/// Exact, case-insensitive on scheme+host, port significant. No wildcard host:
/// the schema's pattern forbids one, and a suffix match here would re-introduce
/// it (`agentos.test.attacker.tld` must not match `agentos.test`).
pub fn origin_allowed(pack: &PolicyPack, origin: &str) -> bool {
    pack.allowlist
        .origins
        .iter()
        .any(|allowed| same_origin(allowed.as_str(), origin))
}

fn same_origin(allowed: &str, candidate: &str) -> bool {
    allowed
        .trim_end_matches('/')
        .eq_ignore_ascii_case(candidate.trim_end_matches('/'))
}

/// The browser serialisation of `raw`'s origin (`https://host[:port]`, host
/// lower-cased and punycoded, default port dropped — the server's
/// `site_grants.normalise_origin` form), or `None` when it is not http(s).
pub fn web_origin(raw: &str) -> Option<String> {
    let url = Url::parse(raw).ok()?;
    crate::jobs::NAVIGABLE_SCHEMES
        .contains(&url.scheme())
        .then(|| url.origin().ascii_serialization())
}

fn action(step: &serde_json::Value) -> Option<&str> {
    step.get("action").and_then(|v| v.as_str())
}

/// The steps the extension replays: after the first login marker, else all.
fn replayed_steps(job: &EdgeJob) -> Vec<serde_json::Value> {
    let Some(steps) = job.payload.get(payload::STEPS).and_then(|v| v.as_array()) else {
        return Vec::new();
    };
    let start = steps
        .iter()
        .position(|step| action(step) == Some(LOGIN_PHASE_END))
        .map_or(0, |marker| marker + 1);
    steps[start..].to_vec()
}

/// H2 on the steps: nothing filled, nothing submitted, something produced.
fn steps_read(steps: &[serde_json::Value]) -> bool {
    let fills = steps
        .iter()
        .any(|s| action(s).is_some_and(|a| FILLING_ACTIONS.contains(&a)));
    let submits = steps
        .iter()
        .any(|s| s.get("submits").and_then(|v| v.as_bool()) == Some(true));
    let produces = steps
        .iter()
        .any(|s| action(s).is_some_and(|a| ARTIFACT_ACTIONS.contains(&a)));
    !fills && !submits && produces
}

/// `${X}` → `params[X]`, one pass, like `steps.ts::resolveValue` (names
/// `[A-Za-z0-9_.-]+`; anything else stays literal). A missing name or a
/// non-string value is `None` — the extension would refuse it too.
fn resolve(
    raw: &str,
    params: Option<&serde_json::Map<String, serde_json::Value>>,
) -> Option<String> {
    let mut out = String::with_capacity(raw.len());
    let mut rest = raw;
    while let Some(at) = rest.find("${") {
        out.push_str(&rest[..at]);
        let after = &rest[at + 2..];
        let name = after.find('}').map(|end| &after[..end]).filter(|name| {
            !name.is_empty()
                && name
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'))
        });
        match name {
            Some(name) => {
                out.push_str(params?.get(name)?.as_str()?);
                rest = &after[name.len() + 1..];
            }
            None => {
                out.push('$');
                rest = &rest[at + 1..];
            }
        }
    }
    out.push_str(rest);
    Some(out)
}

#[cfg(test)]
#[path = "web_scope_tests.rs"]
mod tests;
