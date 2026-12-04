//! Reading a form's result back (spec mcp-enablement R-8).
//!
//! A recorded action fills in and submits a web form, then `read_text` steps
//! read the visible text of elements the person explicitly recorded. The
//! extension reports that as `result: {result_field: text}`; this module is
//! the host's side of it:
//!
//! * [`read_done`] parses `result` out of a `replay.done` frame and
//!   refuses anything outside the R-8 shape — this is page text from the
//!   person's own session on its way off the machine, so it is checked whole,
//!   never trimmed to fit;
//! * [`check_result_fields`] holds it to the fields the server asked for
//!   (`payload.result_fields`);
//! * [`upload_json`] is the host's ONE path for uploading something it holds
//!   in memory (a recording or a result) through the presigned PUT;
//! * [`finish`] ties the last two together for the job runner.
//!
//! The values are never logged — only a field count and a byte size.

use std::path::PathBuf;

use super::{ExtensionOutcome, JobError, Outcome, native_capture};
use crate::contracts::EdgeJob;
use crate::http::CoreClient;

type Fields = serde_json::Map<String, serde_json::Value>;

/// What the extension says Chrome downloaded (AD-1).
///
/// A *claim*, not an instruction: `crate::downloads::accept_downloaded` refuses
/// a path outside the user's download folder and a size that does not match.
/// The path never leaves this machine — the server gets the uploaded object's
/// key and digest, not a local filesystem layout.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DownloadReport {
    /// `chrome.downloads.DownloadItem.id`, carried for traceability.
    pub id: i64,
    /// `DownloadItem.filename` — an absolute local path.
    pub path: PathBuf,
    /// `DownloadItem.fileSize` — what the file on disk must measure.
    pub bytes: u64,
}

/// Parses `body.download`.
///
/// Every field is required, and a missing or mistyped one is an **error**, not
/// an absent download. The difference matters: treating a malformed report as
/// "nothing was downloaded" would report the step as succeeded with no
/// artifact, which is the silent-wrong this boundary exists to prevent. An
/// older extension build that still sends a bare string lands here too, and
/// says so instead of half-working.
pub fn read_download_report(value: &serde_json::Value) -> Result<DownloadReport, &'static str> {
    let object = value.as_object().ok_or("download_report_not_object")?;
    let id = object
        .get("id")
        .and_then(|v| v.as_i64())
        .ok_or("download_report_id")?;
    let path = object
        .get("path")
        .and_then(|v| v.as_str())
        .filter(|p| !p.is_empty())
        .ok_or("download_report_path")?;
    let bytes = object
        .get("bytes")
        .and_then(|v| v.as_u64())
        .ok_or("download_report_bytes")?;
    Ok(DownloadReport {
        id,
        path: PathBuf::from(path),
        bytes,
    })
}

/// Payload key: the `result_field` of every `read_text` step, in order. Read
/// by the host only — never forwarded to the extension.
pub const RESULT_FIELDS: &str = "result_fields";
/// `error` when the extension's `result` is not the shape R-8 allows.
pub const RESULT_INVALID: &str = "result_invalid";
/// `error` when one replay reports both a download and a read-back result.
pub const RESULT_AND_DOWNLOAD: &str = "result_and_download";
/// `error` when the result's keys are not exactly `payload.result_fields`.
pub const RESULT_FIELDS_MISMATCH: &str = "result_fields_mismatch";
/// Most `read_text` fields one result may carry.
pub const MAX_RESULT_FIELDS: usize = 20;
/// Most characters (Unicode scalars) one result value may carry — the
/// extension's `MAX_READ_TEXT_CHARS`, counted by code point on both sides.
pub const MAX_RESULT_CHARS: usize = 2000;

/// `true` for a name matching `RECORDED_STEP_SCHEMA.result_field.pattern`
/// (`^[a-z][a-z0-9_]{0,63}$`).
pub fn is_result_field_name(name: &str) -> bool {
    let mut chars = name.chars();
    matches!(chars.next(), Some(c) if c.is_ascii_lowercase())
        && name.len() <= 64
        && chars.all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_')
}

/// Parses `body.result`: a non-empty object of at most [`MAX_RESULT_FIELDS`]
/// entries, each key a result-field name and each value a non-empty string of
/// at most [`MAX_RESULT_CHARS`]. Anything else is [`RESULT_INVALID`].
pub fn read_result(value: &serde_json::Value) -> Result<Fields, &'static str> {
    let object = value.as_object().ok_or(RESULT_INVALID)?;
    if object.is_empty() || object.len() > MAX_RESULT_FIELDS {
        return Err(RESULT_INVALID);
    }
    for (key, value) in object {
        let text = value.as_str().ok_or(RESULT_INVALID)?;
        if !is_result_field_name(key)
            || text.trim().is_empty()
            || text.chars().count() > MAX_RESULT_CHARS
        {
            return Err(RESULT_INVALID);
        }
    }
    Ok(object.clone())
}

/// Reads a successful `replay.done` body into [`ExtensionOutcome::Done`].
///
/// `result` absent or null ⇒ no `read_text` ran. One artifact per job — the
/// server signed ONE PUT — so a result next to a download is
/// [`RESULT_AND_DOWNLOAD`], and a `capture` (R-18) next to either is
/// [`native_capture::CAPTURE_AND_OTHER`], never one of them silently dropped.
pub fn read_done(body: &Fields) -> ExtensionOutcome {
    let failed = |reason: &str| ExtensionOutcome::Failed {
        reason: reason.to_string(),
    };
    let result = match body.get("result") {
        None | Some(serde_json::Value::Null) => None,
        Some(value) => match read_result(value) {
            Ok(result) => Some(result),
            Err(reason) => return failed(reason),
        },
    };
    let present = |key: &str| !matches!(body.get(key), None | Some(serde_json::Value::Null));
    if present(native_capture::CAPTURE_KEY) {
        if result.is_some() || present("download") {
            return failed(native_capture::CAPTURE_AND_OTHER);
        }
        return match native_capture::read_report(&body[native_capture::CAPTURE_KEY]) {
            Ok(report) => ExtensionOutcome::Captured { report },
            Err(reason) => failed(reason),
        };
    }
    match body.get("download") {
        // Absent (or explicitly null) ⇒ the replay downloaded nothing, which is
        // a legitimate success for a read-only portal step.
        None | Some(serde_json::Value::Null) => ExtensionOutcome::Done {
            download: None,
            result,
        },
        Some(_) if result.is_some() => failed(RESULT_AND_DOWNLOAD),
        Some(value) => match read_download_report(value) {
            Ok(report) => ExtensionOutcome::Done {
                download: Some(report),
                result: None,
            },
            Err(reason) => failed(reason),
        },
    }
}

/// Holds a reported result to the fields the server asked for.
///
/// When the job carries `payload.result_fields`, the result's keys must be
/// exactly that set — a missing key is a `read_text` that did not run, an
/// extra one is text nobody asked to leave the machine. A job without
/// `result_fields` is not held to it (today's replays). A malformed
/// `result_fields` is a mismatch too: it cannot be satisfied.
pub fn check_result_fields(job: &EdgeJob, result: Option<&Fields>) -> Result<(), &'static str> {
    let Some(expected) = job.payload.get(RESULT_FIELDS) else {
        return Ok(());
    };
    let expected: std::collections::BTreeSet<&str> = expected
        .as_array()
        .ok_or(RESULT_FIELDS_MISMATCH)?
        .iter()
        .map(|v| v.as_str().ok_or(RESULT_FIELDS_MISMATCH))
        .collect::<Result<_, _>>()?;
    let reported: std::collections::BTreeSet<&str> = result
        .map(|r| r.keys().map(String::as_str).collect())
        .unwrap_or_default();
    if expected == reported {
        Ok(())
    } else {
        Err(RESULT_FIELDS_MISMATCH)
    }
}

/// `RECORDED_STEP_SCHEMA` for one recorded step: `result_field` follows its
/// pattern, and a `read_text` step requires it and a non-empty selector list —
/// a recording the server's jsonschema would refuse is refused here first.
pub fn check_read_text_step(index: usize, step: &Fields) -> Result<(), JobError> {
    let read_text = step.get("action").and_then(|v| v.as_str()) == Some("read_text");
    let field_ok = match step.get("result_field") {
        None => !read_text,
        Some(field) => field.as_str().is_some_and(is_result_field_name),
    };
    if !field_ok {
        return Err(JobError::Payload(format!("step_{index}_result_field")));
    }
    let no_selector = step
        .get("selectors")
        .and_then(|v| v.as_array())
        .is_none_or(|a| a.is_empty());
    if read_text && no_selector {
        return Err(JobError::Payload(format!("step_{index}_selectors")));
    }
    Ok(())
}

/// PUTs a JSON value to the presigned target as the job's artifact — the one
/// upload path for everything this host produces in memory.
///
/// Two callers: recorded steps (`record_web`; the canonical recorded-steps JSON
/// `skill_recordings.recorded_steps` holds, so the server stores them without a
/// translation step) and the `{result_field: text}` object a replay read back
/// (R-8; the server reads it back from the object store). `serde_json::Map` is
/// key-ordered here (no `preserve_order` feature), so the same result always
/// yields the same bytes and digest. Nothing is written to this machine's disk.
pub async fn upload_json(
    core: &CoreClient,
    job: &EdgeJob,
    label: &str,
    value: &serde_json::Value,
) -> Outcome {
    let target = match super::upload_target(job) {
        Ok(target) => target,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    let bytes = match serde_json::to_vec(value) {
        Ok(bytes) => bytes,
        Err(err) => return Outcome::failed(format!("encode:{err}")),
    };
    let reference = match super::result_ref(&target, &bytes) {
        Ok(reference) => reference,
        Err(err) => return Outcome::failed(err.degrade_reason().to_string()),
    };
    match core
        .put_bytes(label, &target.url, bytes, &target.content_type)
        .await
    {
        Ok(()) => Outcome::success(reference),
        Err(err) => Outcome::failed(format!("upload:{}", err.code())),
    }
}

/// The outcome of a finished replay as far as its result is concerned:
/// `Some(failed)` on a field mismatch, `Some(upload outcome)` when there is a
/// result to upload, `None` when there is neither (the caller carries on with
/// the download / no-artifact path).
pub async fn finish(core: &CoreClient, job: &EdgeJob, result: Option<Fields>) -> Option<Outcome> {
    if let Err(reason) = check_result_fields(job, result.as_ref()) {
        return Some(Outcome::failed(reason));
    }
    let result = result?;
    let fields = result.len();
    let outcome = upload_json(core, job, "edge.result", &serde_json::Value::Object(result)).await;
    // Counts only — the values are page text from the person's session.
    let bytes = outcome.result_ref.as_ref().map_or(0, |r| r.bytes);
    crate::edge::observe("job_result", &format!("fields:{fields} bytes:{bytes}"));
    Some(outcome)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::jobs::{read_extension_outcome, validate_recorded_steps};

    fn job(kind: &str, payload: serde_json::Value) -> EdgeJob {
        serde_json::from_value(serde_json::json!({
            "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_1", "step_id": "nop-to-khai",
            "kind": kind, "payload": payload,
            "status": "queued", "timeout_at": "2026-10-17T09:00:00Z",
        }))
        .expect("fixture job")
    }

    #[test]
    fn a_read_back_result_is_parsed_and_held_to_its_shape() {
        // R-8. RED when `result` is ignored (the read-back text never reaches
        // the server) or accepted unchecked (arbitrary page content rides out).
        let body = |value: serde_json::Value| -> serde_json::Map<String, serde_json::Value> {
            value.as_object().unwrap().clone()
        };
        let ok = read_extension_outcome(&body(serde_json::json!({
            "status": "success", "steps_run": 3,
            "result": { "so_hoa_don": "0001234", "trang_thai": "Đã gửi" },
        })));
        let ExtensionOutcome::Done {
            download: None,
            result: Some(result),
        } = ok
        else {
            panic!("expected a result: {ok:?}");
        };
        assert_eq!(result["so_hoa_don"], "0001234");
        assert_eq!(result.len(), 2);

        let too_many: serde_json::Map<String, serde_json::Value> = (0..=MAX_RESULT_FIELDS)
            .map(|i| (format!("f{i}"), serde_json::json!("x")))
            .collect();
        for bad in [
            serde_json::json!("0001234"),
            serde_json::json!(["0001234"]),
            serde_json::json!({}),
            serde_json::json!({ "SoHD": "1" }),
            serde_json::json!({ "1so": "1" }),
            serde_json::json!({ "so-hd": "1" }),
            serde_json::json!({ format!("a{}", "b".repeat(64)): "1" }),
            serde_json::json!({ "so_hd": "" }),
            serde_json::json!({ "so_hd": "   " }),
            serde_json::json!({ "so_hd": 1234 }),
            serde_json::json!({ "so_hd": "x".repeat(MAX_RESULT_CHARS + 1) }),
            serde_json::Value::Object(too_many),
        ] {
            assert_eq!(
                read_extension_outcome(&body(
                    serde_json::json!({ "status": "success", "result": bad.clone() })
                )),
                ExtensionOutcome::Failed {
                    reason: RESULT_INVALID.into()
                },
                "{bad}"
            );
        }
        // Counted by character, like the extension's cap: 2000 Vietnamese
        // letters are more than 2000 bytes and still allowed.
        assert!(read_result(&serde_json::json!({ "x": "đ".repeat(MAX_RESULT_CHARS) })).is_ok());
        // A null result is "no read_text ran", not an error.
        assert_eq!(
            read_extension_outcome(&body(
                serde_json::json!({ "status": "success", "result": null })
            )),
            ExtensionOutcome::Done {
                download: None,
                result: None
            }
        );
        // One artifact per job — RED when either half is silently dropped.
        assert_eq!(
            read_extension_outcome(&body(serde_json::json!({
                "status": "success",
                "result": { "so_hd": "1" },
                "download": { "id": 1, "path": "/Users/an/Downloads/x.csv", "bytes": 1 },
            }))),
            ExtensionOutcome::Failed {
                reason: RESULT_AND_DOWNLOAD.into()
            }
        );
    }

    #[test]
    fn the_reported_fields_must_be_exactly_the_ones_the_server_asked_for() {
        let result = |keys: &[&str]| -> serde_json::Map<String, serde_json::Value> {
            keys.iter()
                .map(|k| (k.to_string(), serde_json::json!("v")))
                .collect()
        };
        let asked = job(
            "replay_web",
            serde_json::json!({ "result_fields": ["so_hd", "trang_thai"] }),
        );
        assert_eq!(
            check_result_fields(&asked, Some(&result(&["trang_thai", "so_hd"]))),
            Ok(())
        );
        // RED when the check goes: a missing read, an extra field, or no
        // result at all would each be reported as succeeded.
        for reported in [
            Some(result(&["so_hd"])),
            Some(result(&["so_hd", "trang_thai", "extra"])),
            None,
        ] {
            assert_eq!(
                check_result_fields(&asked, reported.as_ref()),
                Err(RESULT_FIELDS_MISMATCH),
                "{reported:?}"
            );
        }
        let malformed = job(
            "replay_web",
            serde_json::json!({ "result_fields": "so_hd" }),
        );
        assert_eq!(
            check_result_fields(&malformed, Some(&result(&["so_hd"]))),
            Err(RESULT_FIELDS_MISMATCH)
        );
        // A job that asked for no fields is not held to any (today's replays).
        let plain = job("replay_web", serde_json::json!({}));
        assert_eq!(check_result_fields(&plain, None), Ok(()));
        assert_eq!(check_result_fields(&plain, Some(&result(&["x"]))), Ok(()));
        let empty = job("replay_web", serde_json::json!({ "result_fields": [] }));
        assert_eq!(check_result_fields(&empty, None), Ok(()));
    }

    #[test]
    fn a_read_text_step_needs_a_result_field_and_a_selector() {
        let sel = serde_json::json!([{ "strategy": "css", "value": "#so" }]);
        assert!(
            validate_recorded_steps(&serde_json::json!([
                { "seq": 0, "action": "read_text", "result_field": "so_hd", "selectors": sel }
            ]))
            .is_ok()
        );
        for (step, expected) in [
            (
                serde_json::json!({ "seq": 0, "action": "read_text", "selectors": sel }),
                "payload:step_0_result_field",
            ),
            (
                serde_json::json!({ "seq": 0, "action": "read_text", "result_field": "so_hd" }),
                "payload:step_0_selectors",
            ),
            (
                serde_json::json!({ "seq": 0, "action": "read_text", "result_field": "SoHD", "selectors": sel }),
                "payload:step_0_result_field",
            ),
        ] {
            assert_eq!(
                validate_recorded_steps(&serde_json::json!([step]))
                    .unwrap_err()
                    .to_string(),
                expected
            );
        }
    }
}
