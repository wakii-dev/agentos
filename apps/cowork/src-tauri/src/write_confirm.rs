//! Confirming a form submit before it happens (spec mcp-enablement R-13).
//!
//! A recorded form submit runs at L3 while the signed policy pack caps this
//! machine at L2. The pack stays L2: the enforcer lets such a job through ONLY
//! as [`crate::enforcer::Decision::Confirm`], and only when its
//! `payload.confirm` block is well-formed and its summary hashes to
//! `summary_hash` ([`read_confirm`]). The machine then fills the form, stops in
//! front of the commit step (`before_seq`), asks, and runs the commit step only
//! with a server-signed reference that verifies HERE ([`verify_ref`]) — against
//! the key pinned at enrolment, the same key and canonical form as the policy
//! pack (`crate::policy`).
//!
//! This module is the pure half — parse, hash, verify, compare, phrase — so
//! every rule is a unit test. The async flow around it lives in
//! [`crate::write_confirm_run`]; the queue the question travels on is
//! [`crate::write_gate`].
//!
//! Named reasons (a degraded job; the server stops the step, no retry):
//!
//! | Reason | When |
//! |---|---|
//! | [`WRITE_NOT_CONFIRMED`] | the person pressed Huỷ |
//! | [`WRITE_CONFIRM_TIMEOUT`] | nobody decided before the deadline, or the server said `expired` |
//! | [`WRITE_REF_INVALID`] | approved, but the reference is missing, mis-signed, bound to something else, or expired |
//! | [`WRITE_CONFIRM_MISMATCH`] | what the machine filled is not what the summary says |

use std::time::Duration;

use base64::Engine as _;
use chrono::{DateTime, Utc};
use ed25519_dalek::{Signature, VerifyingKey};
use sha2::Digest as _;

use crate::contracts::EdgeJob;
use crate::contracts::schemas::{EdgeJobWriteConfirm, EdgeWriteApprovalRef};
use crate::device::B64;
use crate::policy::{canonical_json, signing_payload};

/// `payload` key of the confirm block (`edge-job.schema.json#/$defs/EdgeJobWriteConfirm`).
pub const CONFIRM: &str = "confirm";

pub const WRITE_NOT_CONFIRMED: &str = "write_not_confirmed";
pub const WRITE_CONFIRM_TIMEOUT: &str = "write_confirm_timeout";
pub const WRITE_REF_INVALID: &str = "write_ref_invalid";
pub const WRITE_CONFIRM_MISMATCH: &str = "write_confirm_mismatch";

/// The highest level a confirmation can ever lift a job to. L4+ is
/// `level_exceeded` whatever it carries (spec R-13 invariant).
pub const CONFIRMABLE_LEVEL: u8 = 3;

/// The longest this machine holds a filled form open waiting for a person.
///
/// Equal to the extension's `PAUSED_SESSION_MAX_MS`
/// (`apps/cowork-extension/src/replay-job.ts`), which detaches a paused tab
/// after the same bound — asserted by a test below, so the host never waits
/// for a session the browser already let go. The server's `timeout_s` (600 s by
/// default) and the job's own `timeout_at` can only shorten it.
pub const MAX_CONFIRM_WAIT: Duration = Duration::from_secs(15 * 60);

/// `EdgeFrameApprovalRequest.summary` cap.
pub const SUMMARY_MAX_CHARS: usize = 1024;

/// `timeout_s` bounds from the contract (the generated type does not enforce them).
const TIMEOUT_RANGE: std::ops::RangeInclusive<i64> = 30..=3600;
/// `fields.maxItems`.
const MAX_FIELDS: usize = 100;

/// One field of the form summary.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FormField {
    pub seq: u64,
    pub label: String,
    /// `None` for a sensitive field: the value was never sent here.
    pub value: Option<String>,
    pub sensitive: bool,
}

/// A parsed, hash-checked `payload.confirm`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WriteConfirm {
    pub before_seq: u64,
    pub summary_hash: String,
    pub timeout_s: u64,
    pub workflow_name: String,
    pub step_name: String,
    pub origin: String,
    pub fields: Vec<FormField>,
}

/// SHA-256 hex of the canonical form — the `decision_hash` / `plan_hash` pattern.
pub fn sha256_canonical(value: &serde_json::Value) -> String {
    let digest = sha2::Sha256::digest(canonical_json(value).as_bytes());
    digest.iter().map(|b| format!("{b:02x}")).collect()
}

/// Reads `payload.confirm`. `Err` names what was wrong, for a log line.
///
/// Shape through the generated type (closed objects, patterns), then what the
/// generated type leaves out: the `timeout_s` range, the field cap, every field
/// before the commit step, no field twice. The hash is taken over the summary
/// **as received**, not a re-serialisation, for the reason `crate::edge::Inbound`
/// keeps raw frames.
pub fn read_confirm(
    payload: &serde_json::Map<String, serde_json::Value>,
) -> Result<WriteConfirm, &'static str> {
    let raw = payload.get(CONFIRM).ok_or("confirm_missing")?;
    let typed: EdgeJobWriteConfirm =
        serde_json::from_value(raw.clone()).map_err(|_| "confirm_shape")?;
    if !TIMEOUT_RANGE.contains(&typed.timeout_s) {
        return Err("confirm_timeout_range");
    }
    if typed.summary.fields.len() > MAX_FIELDS {
        return Err("confirm_too_many_fields");
    }
    let mut seen = std::collections::BTreeSet::new();
    let mut fields = Vec::with_capacity(typed.summary.fields.len());
    for field in &typed.summary.fields {
        if field.seq >= typed.before_seq {
            return Err("confirm_field_after_commit");
        }
        if !seen.insert(field.seq) {
            return Err("confirm_field_twice");
        }
        fields.push(FormField {
            seq: field.seq,
            label: field.label.to_string(),
            // A sensitive value is never shown, even if a server sent one.
            value: field
                .value
                .as_ref()
                .filter(|_| !field.sensitive)
                .map(|v| v.to_string()),
            sensitive: field.sensitive,
        });
    }
    // The person confirms a form on `summary.origin`; the pack allowlist checks
    // `payload.origin`. They must be the same site, or a job could be confirmed
    // for one portal and submitted on another.
    if payload.get("origin").and_then(|v| v.as_str()) != Some(typed.summary.origin.as_str()) {
        return Err("confirm_origin_mismatch");
    }
    let summary = raw.get("summary").ok_or("confirm_shape")?;
    if sha256_canonical(summary) != *typed.summary_hash {
        return Err("confirm_hash_mismatch");
    }
    Ok(WriteConfirm {
        before_seq: typed.before_seq,
        summary_hash: typed.summary_hash.to_string(),
        timeout_s: typed.timeout_s as u64,
        workflow_name: typed.summary.workflow_name.clone(),
        step_name: typed.summary.step_name.clone(),
        origin: typed.summary.origin.clone(),
        fields,
    })
}

/// The R-13 level gate of [`crate::enforcer::decide`]: `Ok(lifted)` — whether the job
/// sits above the pack's `max_level` and may only run as a `Confirm` — or the deny
/// reason. A form submit is only ever a `replay_web` whose block reads: a block that
/// is present but unreadable, or one on another kind, is refused by name and never
/// run as a plain replay (review Pass 2). A lift is exactly one level, never past
/// [`CONFIRMABLE_LEVEL`].
pub fn level_gate(
    max_level: u64,
    request: &crate::enforcer::JobRequest,
) -> Result<bool, &'static str> {
    if request.confirm_invalid
        || (request.write_confirm && request.kind != crate::contracts::EdgeJobKind::ReplayWeb)
    {
        return Err(WRITE_CONFIRM_MISMATCH);
    }
    let lifted = u64::from(request.level) > max_level;
    let confirmable = request.write_confirm
        && u64::from(request.level) == max_level + 1
        && request.level <= CONFIRMABLE_LEVEL;
    if lifted && !confirmable {
        return Err(crate::enforcer::LEVEL_EXCEEDED);
    }
    Ok(lifted)
}

/// When this machine stops waiting: now + the smallest of `timeout_s`,
/// [`MAX_CONFIRM_WAIT`] and the time the job has left.
pub fn deadline(confirm: &WriteConfirm, job: &EdgeJob, now: DateTime<Utc>) -> DateTime<Utc> {
    let wait = Duration::from_secs(confirm.timeout_s).min(MAX_CONFIRM_WAIT);
    let wait = chrono::Duration::from_std(wait).unwrap_or(chrono::Duration::zero());
    (now + wait).min(job.timeout_at)
}

/// The line the person is asked about, ≤ [`SUMMARY_MAX_CHARS`] characters.
/// A sensitive field shows as hidden; no other page content is included.
pub fn summary_text(confirm: &WriteConfirm) -> String {
    let fields: Vec<String> = confirm
        .fields
        .iter()
        .map(|f| match f.value.as_deref() {
            Some(value) if !f.sensitive => format!("{} = {value}", f.label),
            _ => format!("{} = (ẩn)", f.label),
        })
        .collect();
    let text = format!(
        "Gửi biểu mẫu \"{}\" ({}) trên {}: {}",
        confirm.step_name,
        confirm.workflow_name,
        confirm.origin,
        if fields.is_empty() {
            "không có ô nào".to_string()
        } else {
            fields.join("; ")
        }
    );
    if text.chars().count() <= SUMMARY_MAX_CHARS {
        return text;
    }
    let mut cut: String = text.chars().take(SUMMARY_MAX_CHARS - 1).collect();
    cut.push('…');
    cut
}

/// The OS notification for the person at the machine.
pub fn notice(confirm: &WriteConfirm) -> String {
    format!("Cần bạn xác nhận gửi biểu mẫu trên {}", confirm.origin)
}

/// `true` when a `replay.done` body says the extension stopped before the commit step.
pub fn is_paused(body: &serde_json::Map<String, serde_json::Value>) -> bool {
    body.get("status").and_then(|v| v.as_str()) == Some("paused")
}

/// Checks the extension filled exactly what the person is about to be shown.
///
/// `filled` = `[{seq, value}]` for every input/select step run before the
/// commit step, `value: null` for a sensitive one. Every non-sensitive summary
/// field must be there with the same value, and nothing may have been filled
/// that the summary does not show — a value the person is not told about is the
/// silent-wrong this check exists for.
pub fn check_filled(
    confirm: &WriteConfirm,
    body: &serde_json::Map<String, serde_json::Value>,
) -> Result<(), &'static str> {
    let filled = body
        .get("filled")
        .and_then(|v| v.as_array())
        .ok_or("filled_missing")?;
    let mut by_seq = std::collections::BTreeMap::new();
    for entry in filled {
        let seq = entry
            .get("seq")
            .and_then(|v| v.as_u64())
            .ok_or("filled_seq")?;
        let value = match entry.get("value") {
            Some(serde_json::Value::String(s)) => Some(s.as_str()),
            Some(serde_json::Value::Null) => None,
            _ => return Err("filled_value"),
        };
        if by_seq.insert(seq, value).is_some() {
            return Err("filled_twice");
        }
    }
    for field in &confirm.fields {
        let typed = by_seq.remove(&field.seq);
        if field.sensitive {
            // Never compared (and never sent): only its presence matters — it
            // must have been filled, and reported as `null`.
            if typed != Some(None) {
                return Err("filled_differs");
            }
            continue;
        }
        match (field.value.as_deref(), typed) {
            (Some(expected), Some(Some(actual))) if expected == actual => {}
            (None, None | Some(None)) => {}
            _ => return Err("filled_differs"),
        }
    }
    if !by_seq.is_empty() {
        return Err("filled_unannounced");
    }
    Ok(())
}

/// What a reference must be bound to: this job, this machine, this summary.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RefBinding {
    pub job_id: String,
    pub run_id: String,
    pub step_id: String,
    pub device_id: String,
    pub level: u8,
    pub summary_hash: String,
}

impl RefBinding {
    pub fn for_job(job: &EdgeJob, device_id: &str, level: u8, confirm: &WriteConfirm) -> Self {
        Self {
            job_id: job.job_id.as_str().to_string(),
            run_id: job.run_id.as_str().to_string(),
            step_id: job.step_id.as_str().to_string(),
            device_id: device_id.to_string(),
            level,
            summary_hash: confirm.summary_hash.clone(),
        }
    }
}

/// Verifies an `approval_ref` as received. `Err` names the failed check (logged;
/// the job reports [`WRITE_REF_INVALID`] whatever it was).
///
/// Shape, then the signature over `canonical_json(ref − signature)` with the
/// pinned server key, then every binding, then the expiry — a reference is
/// worth nothing until all of them hold.
pub fn verify_ref(
    raw: Option<&serde_json::Value>,
    key: &VerifyingKey,
    binding: &RefBinding,
    now: DateTime<Utc>,
) -> Result<(), &'static str> {
    let raw = raw.filter(|r| !r.is_null()).ok_or("ref_missing")?;
    let reference: EdgeWriteApprovalRef =
        serde_json::from_value(raw.clone()).map_err(|_| "ref_shape")?;
    if *reference.v != 1 {
        return Err("ref_version");
    }
    let sig = B64
        .decode(reference.signature.sig.as_str())
        .map_err(|_| "ref_signature_encoding")?;
    let sig: [u8; 64] = sig.try_into().map_err(|_| "ref_signature_length")?;
    let payload = signing_payload(raw).map_err(|_| "ref_shape")?;
    key.verify_strict(&payload, &Signature::from_bytes(&sig))
        .map_err(|_| "ref_signature")?;
    let bound = reference.job_id.as_str() == binding.job_id
        && reference.run_id.as_str() == binding.run_id
        && reference.step_id.as_str() == binding.step_id;
    if !bound {
        return Err("ref_other_job");
    }
    if reference.device_id.as_str() != binding.device_id {
        return Err("ref_other_device");
    }
    if *reference.level != i64::from(binding.level) {
        return Err("ref_level");
    }
    if *reference.summary_hash != binding.summary_hash {
        return Err("ref_summary_hash");
    }
    if reference.expires_at <= now {
        return Err("ref_expired");
    }
    if reference.issued_at > now + chrono::Duration::seconds(ISSUED_SKEW_S) {
        return Err("ref_issued_future");
    }
    Ok(())
}

/// Clock skew tolerated on `issued_at`: a reference "issued" further in the
/// future than this was not minted by a server sharing our clock.
pub const ISSUED_SKEW_S: i64 = 60;

/// `(approval_id, expires_at)` of a reference that already passed [`verify_ref`]
/// — what the single-use check keys on.
pub fn ref_identity(raw: &serde_json::Value) -> Option<(String, DateTime<Utc>)> {
    let reference: EdgeWriteApprovalRef = serde_json::from_value(raw.clone()).ok()?;
    Some((reference.approval_id.to_string(), reference.expires_at))
}

#[cfg(test)]
#[path = "write_confirm_tests.rs"]
pub(crate) mod tests;
