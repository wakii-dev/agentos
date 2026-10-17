//! Host-side SSE relay.
//!
//! The host holds the bearer, so the host must be the one that opens
//! `POST /chat` and `GET /runs/{id}/events`. But it deliberately does **not**
//! parse the AI-SDK message stream: it forwards raw text chunks to the webview,
//! which owns the one frame parser (`src/api.ts`). One parser, one place — a
//! second copy in Rust would be the classic pair that drifts, and the webview
//! needs its own for the plain-web bundle the Playwright lane drives anyway.
//!
//! What the host *does* enforce here: a byte cap, correct UTF-8 re-assembly
//! across chunk boundaries (Vietnamese text is multi-byte, and a naive
//! per-chunk decode corrupts a character split across two TCP reads), and a
//! fail-loud end frame so the webview can never hang on a silently dropped
//! stream.

use futures_util::StreamExt as _;
use serde::Serialize;

use crate::http::HttpError;

/// Event name carrying stream text to the webview.
pub const STREAM_CHUNK_EVENT: &str = "cowork://stream-chunk";
/// Event name closing a stream, with an error code when it failed.
pub const STREAM_END_EVENT: &str = "cowork://stream-end";

/// Hard cap per stream. A single chat turn is kilobytes; this is three orders of
/// magnitude of headroom and still bounds a runaway producer.
const MAX_STREAM_BYTES: usize = 8 * 1024 * 1024;

/// One piece of stream text, in order.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct StreamChunk {
    pub stream_id: String,
    pub text: String,
}

/// End of a stream. `error` is `None` on a clean close.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct StreamEnd {
    pub stream_id: String,
    pub error: Option<String>,
}

/// Where relayed chunks go. A trait so the relay is testable without a webview.
pub trait ChunkSink: Send + Sync {
    fn chunk(&self, chunk: StreamChunk);
    fn end(&self, end: StreamEnd);
}

/// Emits the longest valid UTF-8 prefix of `buf`, leaving a partial trailing
/// character in place for the next chunk.
///
/// An actually-invalid sequence is replaced and skipped rather than left in the
/// buffer — otherwise one bad byte would stall the stream forever.
fn take_utf8(buf: &mut Vec<u8>) -> String {
    match std::str::from_utf8(buf) {
        Ok(text) => {
            let out = text.to_string();
            buf.clear();
            out
        }
        Err(err) => {
            let valid = err.valid_up_to();
            let mut out =
                String::from_utf8(buf[..valid].to_vec()).expect("prefix validated by from_utf8");
            match err.error_len() {
                // Incomplete tail: keep it, the rest arrives in the next chunk.
                None => {
                    buf.drain(..valid);
                }
                // Malformed: skip the offending bytes so the stream can continue.
                Some(bad) => {
                    out.push(char::REPLACEMENT_CHARACTER);
                    buf.drain(..valid + bad);
                }
            }
            out
        }
    }
}

/// Reads an SSE response to completion, forwarding text to `sink`.
///
/// Always calls [`ChunkSink::end`] exactly once — including on error — so the
/// webview's stream state machine cannot be left waiting.
pub async fn relay(
    stream_id: &str,
    response: reqwest::Response,
    sink: &dyn ChunkSink,
) -> Result<usize, HttpError> {
    let mut body = response.bytes_stream();
    let mut pending: Vec<u8> = Vec::new();
    let mut total = 0usize;
    let mut failure: Option<HttpError> = None;

    while let Some(next) = body.next().await {
        match next {
            Ok(bytes) => {
                total += bytes.len();
                if total > MAX_STREAM_BYTES {
                    failure = Some(HttpError::TooLarge(total));
                    break;
                }
                pending.extend_from_slice(&bytes);
                let text = take_utf8(&mut pending);
                if !text.is_empty() {
                    sink.chunk(StreamChunk {
                        stream_id: stream_id.to_string(),
                        text,
                    });
                }
            }
            Err(_) => {
                failure = Some(HttpError::Transport("stream".into()));
                break;
            }
        }
    }

    // A partial character at EOF is a truncated stream, not text to render.
    if failure.is_none() && !pending.is_empty() {
        failure = Some(HttpError::Transport("truncated_utf8".into()));
    }

    sink.end(StreamEnd {
        stream_id: stream_id.to_string(),
        error: failure.as_ref().map(|e| e.to_string()),
    });
    match failure {
        Some(err) => Err(err),
        None => Ok(total),
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Mutex;

    use super::*;

    #[derive(Default)]
    struct Recorder {
        chunks: Mutex<Vec<StreamChunk>>,
        ends: Mutex<Vec<StreamEnd>>,
    }

    impl ChunkSink for Recorder {
        fn chunk(&self, chunk: StreamChunk) {
            self.chunks.lock().unwrap().push(chunk);
        }
        fn end(&self, end: StreamEnd) {
            self.ends.lock().unwrap().push(end);
        }
    }

    #[test]
    fn utf8_split_across_chunks_is_reassembled_not_corrupted() {
        // "nghỉ" — the ỉ is 3 bytes; split it so a per-chunk decode would break.
        let full = "nghỉ phép";
        let bytes = full.as_bytes();
        let split = full.find('ỉ').expect("char present") + 1;

        let mut buf = bytes[..split].to_vec();
        let first = take_utf8(&mut buf);
        assert_eq!(first, "ngh");
        assert!(!buf.is_empty(), "partial character must be kept");

        buf.extend_from_slice(&bytes[split..]);
        let second = take_utf8(&mut buf);
        assert_eq!(format!("{first}{second}"), full);
        assert!(buf.is_empty());
    }

    #[test]
    fn complete_text_is_emitted_and_the_buffer_drained() {
        let mut buf = "Theo Quy chế nghỉ phép 2026".as_bytes().to_vec();
        assert_eq!(take_utf8(&mut buf), "Theo Quy chế nghỉ phép 2026");
        assert!(buf.is_empty());
    }

    #[test]
    fn a_malformed_byte_is_replaced_instead_of_stalling_the_stream() {
        let mut buf = vec![b'a', 0xff, b'b'];
        let out = take_utf8(&mut buf);
        assert_eq!(out, "a\u{fffd}");
        // The bad byte was consumed, so the next read makes progress.
        assert_eq!(take_utf8(&mut buf), "b");
        assert!(buf.is_empty());
    }

    #[test]
    fn end_frame_shape_is_stable_for_the_webview() {
        let json = serde_json::to_string(&StreamEnd {
            stream_id: "st_1".into(),
            error: None,
        })
        .unwrap();
        assert_eq!(json, r#"{"stream_id":"st_1","error":null}"#);

        let json = serde_json::to_string(&StreamChunk {
            stream_id: "st_1".into(),
            text: "xin chào".into(),
        })
        .unwrap();
        assert_eq!(json, r#"{"stream_id":"st_1","text":"xin chào"}"#);
    }

    #[test]
    fn recorder_sink_sees_chunk_then_end() {
        let recorder = Recorder::default();
        recorder.chunk(StreamChunk {
            stream_id: "st_1".into(),
            text: "a".into(),
        });
        recorder.end(StreamEnd {
            stream_id: "st_1".into(),
            error: Some("transport:stream".into()),
        });
        assert_eq!(recorder.chunks.lock().unwrap().len(), 1);
        assert_eq!(
            recorder.ends.lock().unwrap()[0].error.as_deref(),
            Some("transport:stream")
        );
    }
}
