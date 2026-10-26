//! `capture_page` over native messaging (spec cowork-sheet-row-enrich R-18,
//! R-19, contract H12): the page comes to this host as `replay.chunk` frames
//! instead of a Chrome download, so no download bubble and no file in the
//! person's Downloads folder.
//!
//! This module is the host's pure half of it:
//!
//! * [`advertise`] adds `capture: "native"` to the `replay.start` of a job that
//!   reads a page (a recording with a `capture_page` step) — an extension that
//!   does not see it keeps the download path (R-19);
//! * [`Assembly`] puts the chunks of ONE request back together, in order, under
//!   [`MAX_CAPTURE_BYTES`] — any slip makes the whole capture
//!   [`CAPTURE_CHUNK_INVALID`], and the rest of that request's chunks are ignored;
//! * [`read_report`] parses `replay.done.capture`, and [`verify`] holds the
//!   assembled bytes to it ([`CAPTURE_MISMATCH`]).
//!
//! Routing (which request a chunk belongs to) lives in the bridge
//! (`bridge/capture.rs`); writing and uploading the verified bytes in
//! `browser_job` (the same grant check + presigned PUT as a download). A bad
//! chunk fails ONE job: it is never a reason to drop the channel, and a frame
//! still never exceeds `native::MAX_FRAME_BYTES`.
//!
//! The page bytes are never logged — only counts and reason codes.

use base64::Engine as _;

use crate::contracts::EdgeJob;

/// `replay.start` member that advertises native capture (H12 §1).
pub const CAPTURE_KEY: &str = "capture";
/// Its one valid value. Pinned against `host-input.ts::NATIVE_CAPTURE`.
pub const NATIVE_CAPTURE: &str = "native";
/// The extension → host frame type carrying one slice of the page (H12 §2).
pub const CHUNK_TYPE: &str = "replay.chunk";
/// Most page bytes one capture may assemble to — the extension's
/// `MAX_CAPTURE_BYTES` (12 MiB, H12 §3).
pub const MAX_CAPTURE_BYTES: usize = 12 * 1024 * 1024;
/// `error` when a chunk is out of order, repeated, changes `total`, is not
/// standard padded base64, or takes the capture over [`MAX_CAPTURE_BYTES`].
pub const CAPTURE_CHUNK_INVALID: &str = "capture_chunk_invalid";
/// `error` when `replay.done.capture` does not describe the chunks received
/// (count, length, SHA-256), or names a capture no chunk carried.
pub const CAPTURE_MISMATCH: &str = "capture_mismatch";
/// `error` when one `replay.done` carries `capture` next to `download` or
/// `result` — one artifact per job, the server signed ONE PUT.
pub const CAPTURE_AND_OTHER: &str = "capture_and_other_artifact";
/// `error` when the verified page could not be written into the granted folder.
pub const CAPTURE_WRITE_FAILED: &str = "capture_write_failed";

/// `true` when the job's recording reads a page (has a `capture_page` step).
pub fn reads_page(job: &EdgeJob) -> bool {
    job.payload
        .get(super::payload::STEPS)
        .and_then(|v| v.as_array())
        .is_some_and(|steps| {
            steps
                .iter()
                .any(|s| s.get("action").and_then(|a| a.as_str()) == Some("capture_page"))
        })
}

/// Adds `capture: "native"` to a page-reading job's `replay.start` body.
pub fn advertise(job: &EdgeJob, body: &mut serde_json::Map<String, serde_json::Value>) {
    if reads_page(job) {
        body.insert(CAPTURE_KEY.into(), serde_json::json!(NATIVE_CAPTURE));
    }
}

/// The chunks of one request, as they arrive.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct Assembly {
    total: Option<u64>,
    received: u64,
    bytes: Vec<u8>,
    invalid: bool,
}

impl Assembly {
    /// Takes one `replay.chunk` body. The first violation marks the assembly
    /// invalid for good (its bytes are dropped); later chunks are ignored.
    pub fn push(
        &mut self,
        body: &serde_json::Map<String, serde_json::Value>,
    ) -> Result<(), &'static str> {
        if self.invalid {
            return Err(CAPTURE_CHUNK_INVALID);
        }
        let outcome = self.accept(body);
        if outcome.is_err() {
            self.invalid = true;
            self.bytes = Vec::new();
        }
        outcome
    }

    fn accept(
        &mut self,
        body: &serde_json::Map<String, serde_json::Value>,
    ) -> Result<(), &'static str> {
        const BAD: &str = CAPTURE_CHUNK_INVALID;
        let index = body.get("index").and_then(|v| v.as_u64()).ok_or(BAD)?;
        let total = body
            .get("total")
            .and_then(|v| v.as_u64())
            .filter(|t| *t >= 1)
            .ok_or(BAD)?;
        let data = body.get("data").and_then(|v| v.as_str()).ok_or(BAD)?;
        // In order, exactly once, under one constant `total`.
        if index != self.received || index >= total || self.total.is_some_and(|t| t != total) {
            return Err(BAD);
        }
        // Checked on the estimate first, so an over-cap chunk is never decoded.
        let room = MAX_CAPTURE_BYTES - self.bytes.len();
        if base64::decoded_len_estimate(data.len()) > room + 2 {
            return Err(BAD);
        }
        let decoded = base64::engine::general_purpose::STANDARD
            .decode(data)
            .map_err(|_| BAD)?;
        if decoded.len() > room {
            return Err(BAD);
        }
        self.bytes.extend_from_slice(&decoded);
        self.total = Some(total);
        self.received += 1;
        Ok(())
    }

    pub fn is_invalid(&self) -> bool {
        self.invalid
    }

    /// Chunks accepted so far.
    pub fn received(&self) -> u64 {
        self.received
    }
}

/// `replay.done.capture` (H12 §4).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CaptureReport {
    /// The step's `filename` or the extension's default — checked as a bare
    /// name before anything is written (`jobs::capture::is_bare_filename`).
    pub filename: String,
    pub bytes: u64,
    /// 64 lowercase hex digits.
    pub sha256: String,
    pub chunks: u64,
}

/// Parses `body.capture`. Every member is required; a missing or mistyped one
/// is [`CAPTURE_MISMATCH`] — never "no capture" (that would be a success with
/// no page, the silent-wrong R-19 forbids).
pub fn read_report(value: &serde_json::Value) -> Result<CaptureReport, &'static str> {
    const BAD: &str = CAPTURE_MISMATCH;
    let object = value.as_object().ok_or(BAD)?;
    let filename = object.get("filename").and_then(|v| v.as_str()).ok_or(BAD)?;
    let bytes = object.get("bytes").and_then(|v| v.as_u64()).ok_or(BAD)?;
    let sha256 = object
        .get("sha256")
        .and_then(|v| v.as_str())
        .filter(|s| s.len() == 64 && s.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))
        .ok_or(BAD)?;
    let chunks = object.get("chunks").and_then(|v| v.as_u64()).ok_or(BAD)?;
    Ok(CaptureReport {
        filename: filename.to_string(),
        bytes,
        sha256: sha256.to_string(),
        chunks,
    })
}

/// The assembled page, when it is exactly what `report` describes:
/// `chunks == total == received`, `bytes == len`, SHA-256 equal. No assembly,
/// or one with no chunk, is [`CAPTURE_MISMATCH`]; an invalid one stays
/// [`CAPTURE_CHUNK_INVALID`].
pub fn verify(assembly: Option<Assembly>, report: &CaptureReport) -> Result<Vec<u8>, &'static str> {
    let assembly = assembly.ok_or(CAPTURE_MISMATCH)?;
    if assembly.invalid {
        return Err(CAPTURE_CHUNK_INVALID);
    }
    let complete = assembly.received > 0
        && assembly.total == Some(assembly.received)
        && report.chunks == assembly.received;
    if !complete
        || report.bytes != assembly.bytes.len() as u64
        || super::sha256_hex(&assembly.bytes) != report.sha256
    {
        return Err(CAPTURE_MISMATCH);
    }
    Ok(assembly.bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn b64(bytes: &[u8]) -> String {
        base64::engine::general_purpose::STANDARD.encode(bytes)
    }

    fn chunk(index: u64, total: u64, data: &str) -> serde_json::Map<String, serde_json::Value> {
        serde_json::json!({ "index": index, "total": total, "data": data })
            .as_object()
            .unwrap()
            .clone()
    }

    fn report(bytes: &[u8], chunks: u64) -> CaptureReport {
        CaptureReport {
            filename: "trang-1.html".into(),
            bytes: bytes.len() as u64,
            sha256: crate::jobs::sha256_hex(bytes),
            chunks,
        }
    }

    #[test]
    fn chunks_in_order_assemble_to_the_page_the_report_names() {
        let page = "<!--cowork:captured-url https://x.test/ -->\n<html>xin chào</html>".as_bytes();
        let (a, b) = page.split_at(20);
        let mut assembly = Assembly::default();
        assembly.push(&chunk(0, 2, &b64(a))).unwrap();
        assembly.push(&chunk(1, 2, &b64(b))).unwrap();
        assert_eq!(verify(Some(assembly), &report(page, 2)).unwrap(), page);
        // An empty page is one chunk with `data: ""` (H12 §3).
        let mut empty = Assembly::default();
        empty.push(&chunk(0, 1, "")).unwrap();
        assert_eq!(verify(Some(empty), &report(b"", 1)).unwrap(), b"");
    }

    #[test]
    fn a_chunk_out_of_order_repeated_or_retotalled_invalidates_the_capture() {
        // RED when any of the order checks goes: a page reassembled with a
        // slice missing or doubled would be uploaded as the page.
        let one = b64(b"abc");
        for chunks in [
            vec![chunk(1, 2, &one)],                    // out of order
            vec![chunk(0, 2, &one), chunk(0, 2, &one)], // duplicate
            vec![chunk(0, 2, &one), chunk(1, 3, &one)], // total changes
            vec![chunk(0, 1, &one), chunk(1, 1, &one)], // past total
            vec![chunk(0, 0, &one)],                    // total < 1
        ] {
            let mut assembly = Assembly::default();
            let outcome: Result<Vec<()>, _> = chunks.iter().map(|c| assembly.push(c)).collect();
            assert_eq!(outcome, Err(CAPTURE_CHUNK_INVALID), "{chunks:?}");
            assert!(assembly.is_invalid());
            // Sticky: a correct chunk afterwards does not revive it, and the
            // report cannot either.
            assert_eq!(
                assembly.push(&chunk(0, 1, &one)),
                Err(CAPTURE_CHUNK_INVALID)
            );
            assert_eq!(
                verify(Some(assembly), &report(b"abc", 1)),
                Err(CAPTURE_CHUNK_INVALID)
            );
        }
    }

    #[test]
    fn only_standard_padded_base64_is_accepted() {
        // RED when the decoder is swapped for a lenient or URL-safe one.
        for bad in ["YWJj=", "YQ", "YW_j", "YW-j", "not base64!", "YWJj\n"] {
            let mut assembly = Assembly::default();
            assert_eq!(
                assembly.push(&chunk(0, 1, bad)),
                Err(CAPTURE_CHUNK_INVALID),
                "{bad:?}"
            );
        }
        let mut wrong_type = Assembly::default();
        let mut body = chunk(0, 1, "");
        body.insert("data".into(), serde_json::json!(42));
        assert_eq!(wrong_type.push(&body), Err(CAPTURE_CHUNK_INVALID));
    }

    #[test]
    fn the_capture_may_not_assemble_past_twelve_mebibytes() {
        // RED when the cumulative cap goes (or moves off the extension's).
        assert_eq!(MAX_CAPTURE_BYTES, 12_582_912);
        let slice = vec![b'x'; 716_800];
        let total = MAX_CAPTURE_BYTES.div_ceil(slice.len()) as u64; // 18
        let mut assembly = Assembly::default();
        for index in 0..total - 1 {
            assembly
                .push(&chunk(index, total + 1, &b64(&slice)))
                .unwrap();
        }
        // Exactly up to the cap is fine…
        let rest = MAX_CAPTURE_BYTES - assembly.bytes.len();
        let mut at_cap = assembly.clone();
        at_cap
            .push(&chunk(total - 1, total + 1, &b64(&vec![b'x'; rest])))
            .unwrap();
        assert_eq!(at_cap.bytes.len(), MAX_CAPTURE_BYTES);
        // …one byte more is not, whether in one chunk or the next.
        let mut over = assembly.clone();
        assert_eq!(
            over.push(&chunk(total - 1, total + 1, &b64(&vec![b'x'; rest + 1]))),
            Err(CAPTURE_CHUNK_INVALID)
        );
        assert_eq!(
            at_cap.push(&chunk(total, total + 1, &b64(b"x"))),
            Err(CAPTURE_CHUNK_INVALID)
        );
        assert!(
            at_cap.bytes.is_empty(),
            "an invalid capture holds no page bytes"
        );
    }

    #[test]
    fn a_report_that_does_not_describe_the_chunks_is_a_mismatch() {
        // RED when any of the three checks goes: the server would store a page
        // the extension did not send.
        let page = b"<html>trang</html>";
        let assembled = || {
            let mut assembly = Assembly::default();
            assembly.push(&chunk(0, 1, &b64(page))).unwrap();
            Some(assembly)
        };
        let mut wrong_sha = report(page, 1);
        wrong_sha.sha256 = crate::jobs::sha256_hex(b"other");
        let mut wrong_bytes = report(page, 1);
        wrong_bytes.bytes += 1;
        for bad in [report(page, 2), report(page, 0), wrong_sha, wrong_bytes] {
            assert_eq!(verify(assembled(), &bad), Err(CAPTURE_MISMATCH), "{bad:?}");
        }
        // Fewer chunks arrived than `total` said.
        let mut partial = Assembly::default();
        partial.push(&chunk(0, 2, &b64(page))).unwrap();
        assert_eq!(
            verify(Some(partial), &report(page, 1)),
            Err(CAPTURE_MISMATCH)
        );
        // A capture no chunk carried — zero chunks, or no assembly at all.
        assert_eq!(
            verify(Some(Assembly::default()), &report(b"", 0)),
            Err(CAPTURE_MISMATCH)
        );
        assert_eq!(verify(None, &report(page, 1)), Err(CAPTURE_MISMATCH));
    }

    #[test]
    fn the_capture_report_is_read_member_by_member() {
        let sha = crate::jobs::sha256_hex(b"x");
        let good =
            serde_json::json!({ "filename": "p.html", "bytes": 1, "sha256": sha, "chunks": 1 });
        assert_eq!(read_report(&good).unwrap().chunks, 1);
        for member in ["filename", "bytes", "sha256", "chunks"] {
            let mut bad = good.clone();
            bad.as_object_mut().unwrap().remove(member);
            assert_eq!(read_report(&bad), Err(CAPTURE_MISMATCH), "{member}");
        }
        let mut upper = good.clone();
        upper["sha256"] = serde_json::json!(sha.to_uppercase());
        assert_eq!(
            read_report(&upper),
            Err(CAPTURE_MISMATCH),
            "lowercase hex only"
        );
        assert_eq!(
            read_report(&serde_json::json!("p.html")),
            Err(CAPTURE_MISMATCH)
        );
    }
}
