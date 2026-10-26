//! The native page capture (spec cowork-sheet-row-enrich R-18/R-19, contract
//! H12) compared across the two sides, like `native_bridge.rs` — split from it
//! for the test-file budget (§6.2). Textual comparisons against the real
//! extension sources on purpose: there is no generator for this surface.

use std::fs;
use std::path::PathBuf;

fn read(relative: &str) -> String {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../..")
        .join(relative);
    fs::read_to_string(&path).unwrap_or_else(|e| panic!("read {}: {e}", path.display()))
}

/// The source without comment-only lines, so prose cannot satisfy a pin.
fn code_only(source: &str) -> String {
    source
        .lines()
        .filter(|line| {
            let trimmed = line.trim_start();
            !(trimmed.starts_with("//") || trimmed.starts_with("/*") || trimmed.starts_with('*'))
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// The native page capture (spec cowork-sheet-row-enrich R-18/R-19, H12),
/// pinned member-by-member on both sides like the download report above.
///
/// RED when either side renames a `replay.chunk` or `replay.done.capture`
/// member, spells the capability flag differently, moves the 12 MiB cap off the
/// extension's, or lets a full chunk outgrow the 1 MiB frame both sides enforce
/// (the channel would drop the frame and the job would wait for a page that
/// never arrives).
#[test]
fn the_native_capture_is_the_same_on_both_sides() {
    use cowork::jobs::native_capture as nc;
    let native = read("apps/cowork-extension/src/capture-native.ts");
    let host_input = read("apps/cowork-extension/src/host-input.ts");
    let worker =
        read("apps/cowork-extension/src/sw.ts") + &read("apps/cowork-extension/src/replay-job.ts");

    // The flag: one value, read by the extension under the key the host sends.
    assert!(
        host_input.contains(&format!(
            "export const NATIVE_CAPTURE = \"{}\";",
            nc::NATIVE_CAPTURE
        )),
        "jobs::native_capture::NATIVE_CAPTURE and host-input.ts drifted"
    );
    assert!(
        code_only(&worker).contains(&format!("message.{}", nc::CAPTURE_KEY)),
        "replay.start must read `capture`, or every page goes through Chrome Downloads"
    );
    // The chunk frame type is the extension's, and it is the host's list.
    assert!(cowork::native::EXTENSION_MESSAGE_TYPES.contains(&nc::CHUNK_TYPE));
    assert!(code_only(&worker).contains(&format!("\"{}\"", nc::CHUNK_TYPE)));

    // `replay.chunk {index,total,data}`: the extension's type declares exactly
    // the members the host's assembler reads…
    const CHUNK: [&str; 3] = ["index", "total", "data"];
    assert!(
        native.contains(&format!(
            "type CaptureChunk = {{ {}: number; {}: number; {}: string }};",
            CHUNK[0], CHUNK[1], CHUNK[2]
        )),
        "CaptureChunk drifted from the host's assembler"
    );
    let mut assembly = nc::Assembly::default();
    let mut chunk = serde_json::Map::new();
    chunk.insert(CHUNK[0].into(), serde_json::json!(0));
    chunk.insert(CHUNK[1].into(), serde_json::json!(1));
    chunk.insert(CHUNK[2].into(), serde_json::json!("PGh0bWw+"));
    assembly
        .push(&chunk)
        .expect("the host takes the chunk the extension sends");

    // …and `replay.done.capture {filename,bytes,sha256,chunks}` likewise.
    const CAPTURE: [&str; 4] = ["filename", "bytes", "sha256", "chunks"];
    assert!(
        native.contains(&format!(
            "type CaptureDescriptor = {{ {}: string; {}: number; {}: string; {}: number }};",
            CAPTURE[0], CAPTURE[1], CAPTURE[2], CAPTURE[3]
        )),
        "CaptureDescriptor drifted from jobs::native_capture::read_report"
    );
    let mut report = serde_json::Map::new();
    report.insert(CAPTURE[0].into(), serde_json::json!("trang-1.html"));
    report.insert(CAPTURE[1].into(), serde_json::json!(6));
    report.insert(
        CAPTURE[2].into(),
        serde_json::json!(cowork::jobs::sha256_hex(b"<html>")),
    );
    report.insert(CAPTURE[3].into(), serde_json::json!(1));
    let report = nc::read_report(&serde_json::Value::Object(report))
        .expect("the host must parse the capture the extension reports");
    assert_eq!(
        nc::verify(Some(assembly), &report).expect("and verify it"),
        b"<html>"
    );
    // The extension hashes with lowercase hex, which is all the host accepts.
    assert!(native.contains("toString(16).padStart(2, \"0\")"));

    // The cap is the extension's own.
    assert_eq!(nc::MAX_CAPTURE_BYTES, 12 * 1024 * 1024);
    assert!(
        read("apps/cowork-extension/src/capture.ts")
            .contains("export const MAX_CAPTURE_BYTES = 12 * 1024 * 1024;"),
        "MAX_CAPTURE_BYTES drifted"
    );
    // A full chunk, base64 + the envelope, fits a native frame with room to spare.
    let declared = native
        .lines()
        .find_map(|l| l.strip_prefix("export const CAPTURE_CHUNK_BYTES = "))
        .expect("CAPTURE_CHUNK_BYTES must exist in capture-native.ts");
    let chunk_bytes: usize = declared
        .trim_end_matches(';')
        .replace('_', "")
        .parse()
        .expect("a number");
    let frame = serde_json::json!({
        "v": 1, "id": "nm_4294967295", "type": nc::CHUNK_TYPE,
        "index": 17, "total": 18, "data": "A".repeat(chunk_bytes.div_ceil(3) * 4),
    });
    assert!(
        cowork::native::encode_frame(&frame).is_ok(),
        "a full replay.chunk must fit native::MAX_FRAME_BYTES"
    );
}
