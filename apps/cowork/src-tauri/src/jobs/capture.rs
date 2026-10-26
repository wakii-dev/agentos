//! `capture_page` (spec cowork-sheet-row-enrich H1): the replay saves the page's
//! HTML through the SAME download watcher as a `download` step, so the outcome
//! is an ordinary `download` report and goes through the one verify → move →
//! presigned-PUT path (`browser_job::upload_download`). The only new field is
//! the step's `filename`, checked here the way the server's schema
//! (`RECORDED_STEP_SCHEMA.filename`) and the extension (`steps.ts::isBareFilename`)
//! check it.

use super::JobError;

/// `RECORDED_STEP_SCHEMA.properties.filename.maxLength` — counted in code
/// points, as jsonschema and the extension count it.
pub const FILENAME_MAX_CHARS: usize = 200;

/// `true` for a bare file name: 1–[`FILENAME_MAX_CHARS`] characters, no `/` or
/// `\`, no leading dot — so the saved page can be neither steered into another
/// folder nor hidden.
pub fn is_bare_filename(name: &str) -> bool {
    let length = name.chars().count();
    (1..=FILENAME_MAX_CHARS).contains(&length)
        && !name.starts_with('.')
        && !name.contains(['/', '\\'])
}

/// A step's `filename`, when present, must be a bare name (any action — the
/// schema property is top-level). Refused as `step_<index>_filename`.
pub fn check_filename(
    index: usize,
    step: &serde_json::Map<String, serde_json::Value>,
) -> Result<(), JobError> {
    match step.get("filename") {
        None => Ok(()),
        Some(value) if value.as_str().is_some_and(is_bare_filename) => Ok(()),
        Some(_) => Err(JobError::Payload(format!("step_{index}_filename"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::jobs::validate_recorded_steps;

    #[test]
    fn a_capture_step_is_a_recorded_step_with_a_bare_filename() {
        // RED when `capture_page` leaves RECORDED_ACTIONS: the platform-made
        // "đọc trang" recording could not be saved through this host.
        let steps = serde_json::json!([
            { "seq": 1, "action": "navigate", "url": "https://www.example.vn/p/1" },
            { "seq": 2, "action": "capture_page", "filename": "trang-1.html" },
            { "seq": 3, "action": "capture_page" },
        ]);
        assert_eq!(validate_recorded_steps(&steps).unwrap().len(), 3);
    }

    #[test]
    fn a_filename_that_is_not_a_bare_name_is_refused() {
        let long = "a".repeat(FILENAME_MAX_CHARS + 1);
        for bad in [
            serde_json::json!(""),
            serde_json::json!(".hidden.html"),
            serde_json::json!("../x.html"),
            serde_json::json!("a/b.html"),
            serde_json::json!("a\\b.html"),
            serde_json::json!(long),
            serde_json::json!(42),
        ] {
            let steps = serde_json::json!([
                { "seq": 1, "action": "capture_page", "filename": bad.clone() },
            ]);
            let err = validate_recorded_steps(&steps).unwrap_err();
            assert_eq!(err, JobError::Payload("step_0_filename".into()), "{bad}");
        }
        // The bound is inclusive and counts characters, not bytes.
        assert!(is_bare_filename(&"đ".repeat(FILENAME_MAX_CHARS)));
    }
}
