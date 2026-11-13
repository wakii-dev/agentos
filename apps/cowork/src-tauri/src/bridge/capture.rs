//! Where `replay.chunk` frames go (spec cowork-sheet-row-enrich R-18, H12 §5).
//!
//! Routing lives here, in the bridge, because only the bridge sees frames: a
//! chunk carries the envelope id of the `replay.start` it belongs to, and is
//! taken only when
//!
//! * that request asked for chunks — [`ExtensionBridge::request_capture_in`]
//!   registered an [`Assembly`] under its id before sending — and
//! * the request is still pending, owed by the profile the chunk came from.
//!
//! Anything else is ignored, logged and counted with the orphan replies: an
//! extension must not be able to feed bytes into a job the host never asked to
//! read a page. A chunk that breaks the order / base64 / 12 MiB rules marks its
//! assembly invalid (the job fails `capture_chunk_invalid`); it is never an
//! error of the connection, which keeps serving every other frame.
//!
//! The assembly is removed when its request ends, however it ends (answer,
//! timeout, connection gone), so a capture can never outlive its job.

use std::sync::atomic::Ordering;

use super::{ExtensionBridge, ExtensionFrame, NativeError, ProfileSlot};
use crate::jobs::native_capture::Assembly;

impl ExtensionBridge {
    /// [`ExtensionBridge::request_in`] for a request whose answer may come as
    /// page chunks: returns the `*.done` with the chunks received for it
    /// (`None` when none arrived).
    pub async fn request_capture_in(
        &self,
        slot: &ProfileSlot,
        kind: &str,
        body: serde_json::Map<String, serde_json::Value>,
    ) -> Result<(ExtensionFrame, Option<Assembly>), NativeError> {
        let id = self.new_id();
        self.captures
            .lock()
            .expect("bridge poisoned")
            .insert(id.clone(), Assembly::default());
        // Removed on drop too: a job aborted mid-request (unlink/revoke,
        // `channel::Running::abort_all`) drops this future, and its buffer
        // must not stay in the bridge — nor keep taking chunks — for the life
        // of the app.
        let registered = Registered { bridge: self, id };
        let answer = self
            .request_as(slot, kind, registered.id.clone(), body)
            .await;
        let assembly = registered
            .take()
            .filter(|a| a.is_invalid() || a.received() > 0);
        answer.map(|done| (done, assembly))
    }

    /// Takes one `replay.chunk` from `slot`'s connection (see the module docs).
    pub(super) fn deliver_chunk(&self, slot: &ProfileSlot, frame: ExtensionFrame) {
        let owed = matches!(
            self.pending.lock().expect("bridge poisoned").get(&frame.id),
            Some((owner, _)) if owner == slot
        );
        let mut captures = self.captures.lock().expect("bridge poisoned");
        let Some(assembly) = captures.get_mut(&frame.id).filter(|_| owed) else {
            drop(captures);
            self.orphan_replies.fetch_add(1, Ordering::Relaxed);
            eprintln!(
                "agentos_cowork_native orphan_chunk type={} id={}",
                frame.kind, frame.id
            );
            return;
        };
        let was_invalid = assembly.is_invalid();
        if let Err(reason) = assembly.push(&frame.body)
            && !was_invalid
        {
            eprintln!(
                "agentos_cowork_native {reason} id={} received={}",
                frame.id,
                assembly.received()
            );
        }
    }
}

/// One request's entry in `ExtensionBridge::captures`, removed exactly once:
/// by [`Registered::take`] when the request answers, or on drop when its
/// future is cancelled.
struct Registered<'b> {
    bridge: &'b ExtensionBridge,
    id: String,
}

impl Registered<'_> {
    fn take(self) -> Option<Assembly> {
        self.remove()
    }

    fn remove(&self) -> Option<Assembly> {
        // Never panic in drop: a poisoned map is the bridge's problem already.
        self.bridge
            .captures
            .lock()
            .ok()
            .and_then(|mut captures| captures.remove(&self.id))
    }
}

impl Drop for Registered<'_> {
    fn drop(&mut self) {
        self.remove();
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;
    use std::time::Duration;

    use base64::Engine as _;

    use super::*;
    use crate::jobs::native_capture::{CAPTURE_CHUNK_INVALID, CHUNK_TYPE, verify};
    use crate::native::{bridge_hello, read_frame, write_frame};

    fn chunk(id: &str, index: u64, total: u64, data: &str) -> serde_json::Value {
        serde_json::json!({
            "v": 1, "id": id, "type": CHUNK_TYPE, "index": index, "total": total, "data": data,
        })
    }

    fn b64(bytes: &[u8]) -> String {
        base64::engine::general_purpose::STANDARD.encode(bytes)
    }

    /// A connected extension (over the real `serve_connection`) that answers
    /// the first instruction with `frames(id)` and then serves `replay.cancel`
    /// with a `replay.done` — proof the channel is still alive afterwards.
    async fn served(
        frames: impl Fn(&str) -> Vec<serde_json::Value> + Send + 'static,
    ) -> Arc<ExtensionBridge> {
        let bridge = Arc::new(ExtensionBridge::new());
        let (app, mut ext) = tokio::io::duplex(4 * 1024 * 1024);
        {
            let bridge = bridge.clone();
            tokio::spawn(async move { super::super::serve_connection(&bridge, app).await });
        }
        tokio::spawn(async move {
            let hello = bridge_hello(None, "ljgmklfooocbibfinifilbonbheiopkh", Ok(None));
            write_frame(&mut ext, &hello).await.unwrap();
            let mut first = true;
            while let Ok(Some(raw)) = read_frame(&mut ext).await {
                let id = raw["id"].as_str().unwrap().to_string();
                let out = if first {
                    frames(&id)
                } else {
                    vec![
                        serde_json::json!({ "v": 1, "id": id, "type": "replay.done", "status": "success" }),
                    ]
                };
                first = false;
                for frame in out {
                    write_frame(&mut ext, &frame).await.unwrap();
                }
            }
        });
        while !bridge.is_connected() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        bridge
    }

    fn done(id: &str) -> serde_json::Value {
        serde_json::json!({ "v": 1, "id": id, "type": "replay.done", "status": "success" })
    }

    async fn still_serves(bridge: &ExtensionBridge) {
        let again = bridge
            .request("replay.cancel", serde_json::Map::new())
            .await
            .expect("the channel survived the bad chunk");
        assert_eq!(again.kind, "replay.done");
    }

    #[tokio::test]
    async fn chunks_reach_the_request_they_name_and_come_back_with_its_done() {
        let page = b"<html>trang 1</html>".to_vec();
        let (a, b) = (page[..7].to_vec(), page[7..].to_vec());
        let bridge = served(move |id| {
            vec![
                chunk(id, 0, 2, &b64(&a)),
                chunk(id, 1, 2, &b64(&b)),
                done(id),
            ]
        })
        .await;
        let (answer, assembly) = bridge
            .request_capture_in(
                &ProfileSlot::Default,
                "replay.start",
                serde_json::Map::new(),
            )
            .await
            .unwrap();
        assert_eq!(answer.kind, "replay.done");
        let report = crate::jobs::native_capture::CaptureReport {
            filename: "p.html".into(),
            bytes: page.len() as u64,
            sha256: crate::jobs::sha256_hex(&page),
            chunks: 2,
        };
        assert_eq!(verify(assembly, &report).unwrap(), page);
        assert_eq!(bridge.orphan_replies(), 0);
        assert!(
            bridge.captures.lock().unwrap().is_empty(),
            "removed with its request"
        );
    }

    #[tokio::test]
    async fn a_bad_chunk_fails_the_capture_but_never_the_channel() {
        // RED when a chunk error is turned into a connection error (every other
        // job on this profile would be dropped) or is ignored (the page would
        // be reassembled with the bad slice skipped).
        for bad in ["not base64!", "YQ"] {
            let bad = bad.to_string();
            let bridge = served(move |id| {
                vec![
                    chunk(id, 0, 2, &b64(b"ab")),
                    chunk(id, 1, 2, &bad),
                    done(id),
                ]
            })
            .await;
            let (_, assembly) = bridge
                .request_capture_in(
                    &ProfileSlot::Default,
                    "replay.start",
                    serde_json::Map::new(),
                )
                .await
                .unwrap();
            let assembly = assembly.expect("an invalid capture is handed over, not dropped");
            assert!(assembly.is_invalid());
            assert_eq!(
                verify(
                    Some(assembly),
                    &crate::jobs::native_capture::CaptureReport {
                        filename: "p.html".into(),
                        bytes: 2,
                        sha256: crate::jobs::sha256_hex(b"ab"),
                        chunks: 2,
                    }
                ),
                Err(CAPTURE_CHUNK_INVALID)
            );
            still_serves(&bridge).await;
        }
    }

    #[tokio::test]
    async fn a_chunk_for_a_request_that_did_not_ask_is_ignored_and_counted() {
        // RED when routing accepts any id: an extension could feed a page into a
        // job the host never asked to read one, or into nobody's buffer.
        let bridge = served(|id| {
            vec![
                chunk(id, 0, 1, &b64(b"x")),
                chunk("nm_999", 0, 1, &b64(b"x")),
                done(id),
            ]
        })
        .await;
        let answer = bridge
            .request("replay.start", serde_json::Map::new())
            .await
            .unwrap();
        assert_eq!(
            answer.kind, "replay.done",
            "the ignored chunks do not answer it"
        );
        assert_eq!(bridge.orphan_replies(), 2);
        assert!(bridge.captures.lock().unwrap().is_empty());
        still_serves(&bridge).await;
    }

    #[tokio::test]
    async fn an_aborted_request_leaves_no_buffer_behind() {
        // RED when the entry is only removed after `request_as` returns: a job
        // aborted mid-capture (unlink/revoke) would leave its buffer — up to
        // 12 MiB, still taking chunks — in the bridge for the life of the app.
        let bridge = Arc::new(ExtensionBridge::new());
        let (tx, mut rx) = tokio::sync::mpsc::channel(4);
        bridge.attach_from(ProfileSlot::Default, tx, None);
        let task = {
            let bridge = bridge.clone();
            tokio::spawn(async move {
                bridge
                    .request_capture_in(
                        &ProfileSlot::Default,
                        "replay.start",
                        serde_json::Map::new(),
                    )
                    .await
            })
        };
        let sent = rx.recv().await.expect("the start went out");
        let id = sent["id"].as_str().unwrap().to_string();
        let frame = crate::native::parse_extension_frame(&chunk(&id, 0, 2, &b64(b"ab"))).unwrap();
        bridge.deliver_from(&ProfileSlot::Default, frame);
        assert_eq!(bridge.captures.lock().unwrap()[&id].received(), 1);
        task.abort();
        let _ = task.await;
        assert!(
            bridge.captures.lock().unwrap().is_empty(),
            "freed with the job"
        );
        // And a later chunk for it is an orphan, not a new buffer.
        let late = crate::native::parse_extension_frame(&chunk(&id, 1, 2, &b64(b"cd"))).unwrap();
        bridge.deliver_from(&ProfileSlot::Default, late);
        assert!(bridge.captures.lock().unwrap().is_empty());
    }

    #[test]
    fn a_chunk_from_another_profile_is_not_taken() {
        let bridge = ExtensionBridge::new();
        let (tx, _rx) = tokio::sync::oneshot::channel();
        bridge
            .pending
            .lock()
            .unwrap()
            .insert("nm_1".into(), (ProfileSlot::Isolated("k".into()), tx));
        bridge
            .captures
            .lock()
            .unwrap()
            .insert("nm_1".into(), Assembly::default());
        let frame = crate::native::parse_extension_frame(&chunk("nm_1", 0, 1, "")).unwrap();
        bridge.deliver_from(&ProfileSlot::Default, frame);
        assert_eq!(bridge.captures.lock().unwrap()["nm_1"].received(), 0);
        assert_eq!(bridge.orphan_replies(), 1);
    }
}
