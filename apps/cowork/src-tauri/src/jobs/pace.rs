//! How a replay job shares the person's browser (spec cowork-sheet-row-enrich
//! R-6): a 200-row run reads one page per row, so it
//!
//! * runs in a window of its own when the job says `tab: "dedicated"` — the
//!   host only checks and forwards the word; the extension opens and closes the
//!   window (`apps/cowork-extension/src/cdp.ts::attachJobWindow`);
//! * is spaced per origin when the job carries `pace: {min_interval_ms,
//!   jitter_ms}` — the host holds the job until `last start + min_interval +
//!   rand[0, jitter]` before it is decided and handed to the extension.
//!
//! Absent ⇒ exactly the behaviour before R-6: the active tab, no wait.
//!
//! The wait happens BEFORE the enforcer decides ([`crate::runtime::execute`]),
//! so a pack that changes while a job waits (a site grant revoked) is the pack
//! that job is decided against. It is a `tokio` sleep inside the job's own
//! task, so aborting the task (a revoke, `channel::Running::abort_all`) ends
//! it, and a job for another origin never waits behind it.

use std::collections::HashMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use super::payload;
use crate::contracts::{EdgeJob, EdgeJobKind};

/// The one `tab` value a job may carry. Pinned against the extension's
/// `host-input.ts::DEDICATED_TAB` by `tests/native_bridge.rs`.
pub const DEDICATED_TAB: &str = "dedicated";

/// Largest `min_interval_ms` / `jitter_ms` accepted: one minute each. A larger
/// spacing would hold a job past what any person waiting on a run expects.
pub const PACE_MAX_MS: u64 = 60_000;

/// `error` when `tab` is anything but absent or [`DEDICATED_TAB`].
pub const BAD_TAB: &str = "payload:tab";
/// `error` when `pace` is not `{min_interval_ms, jitter_ms}` within the caps.
pub const BAD_PACE: &str = "payload:pace";

/// Spacing between two replays to one origin.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Pace {
    pub min_interval: Duration,
    pub jitter: Duration,
}

/// `payload.tab`: `Ok(None)` when absent, `Ok(Some("dedicated"))`, else
/// [`BAD_TAB`] — refused, never read as "the active tab", which is exactly what
/// the server asked to avoid.
pub fn read_tab(job: &EdgeJob) -> Result<Option<&'static str>, &'static str> {
    match job.payload.get(payload::TAB) {
        None => Ok(None),
        Some(value) if value.as_str() == Some(DEDICATED_TAB) => Ok(Some(DEDICATED_TAB)),
        Some(_) => Err(BAD_TAB),
    }
}

/// `payload.pace`: `Ok(None)` when absent; both members required, whole
/// non-negative milliseconds ≤ [`PACE_MAX_MS`], no other member — else
/// [`BAD_PACE`].
pub fn read_pace(job: &EdgeJob) -> Result<Option<Pace>, &'static str> {
    let Some(raw) = job.payload.get(payload::PACE) else {
        return Ok(None);
    };
    let object = raw.as_object().ok_or(BAD_PACE)?;
    if object.len() != 2 {
        return Err(BAD_PACE);
    }
    let millis = |key: &str| {
        object
            .get(key)
            .and_then(|v| v.as_u64())
            .filter(|ms| *ms <= PACE_MAX_MS)
            .map(Duration::from_millis)
            .ok_or(BAD_PACE)
    };
    Ok(Some(Pace {
        min_interval: millis("min_interval_ms")?,
        jitter: millis("jitter_ms")?,
    }))
}

/// How long a start is remembered: past this, no pace can still apply.
const REMEMBER: Duration = Duration::from_millis(2 * PACE_MAX_MS);

/// The last (or next reserved) start per origin, in this process.
#[derive(Debug, Default)]
pub struct Pacer {
    starts: Mutex<HashMap<String, Instant>>,
}

impl Pacer {
    /// Reserves the start of a job to `origin` and returns it: `now` for the
    /// first job, else `max(now, last + min_interval + jitter_draw)`. Reserved
    /// at once, so two jobs that arrive together are spaced too. The clock and
    /// the random draw are arguments, so the timing is testable without sleeps.
    pub fn reserve(
        &self,
        origin: &str,
        pace: Pace,
        now: Instant,
        jitter_draw: Duration,
    ) -> Instant {
        let mut starts = self.starts.lock().expect("pacer poisoned");
        starts.retain(|_, last| now.saturating_duration_since(*last) < REMEMBER);
        let start = match starts.get(origin) {
            Some(last) => (*last + pace.min_interval + jitter_draw.min(pace.jitter)).max(now),
            None => now,
        };
        starts.insert(origin.to_string(), start);
        start
    }

    /// Holds a paced `replay_web` job until its turn for its origin. Returns at
    /// once for any other kind, no `pace`, or a `pace` [`read_pace`] refuses —
    /// that job is then failed by `job_kinds::extension_body`, with the
    /// decision's policy version, rather than here.
    pub async fn wait_for_turn(&self, job: &EdgeJob) {
        if job.kind != EdgeJobKind::ReplayWeb {
            return;
        }
        let Ok(Some(pace)) = read_pace(job) else {
            return;
        };
        let origin = job
            .payload
            .get(payload::ORIGIN)
            .and_then(|v| v.as_str())
            .and_then(crate::web_scope::web_origin)
            .unwrap_or_default();
        let start = self.reserve(&origin, pace, Instant::now(), draw(pace.jitter));
        tokio::time::sleep_until(tokio::time::Instant::from_std(start)).await;
    }
}

/// A uniform-enough draw in `[0, max]` (millisecond steps). Not a secret, so
/// the modulo bias of one `u64` is irrelevant.
fn draw(max: Duration) -> Duration {
    let span = max.as_millis() as u64;
    if span == 0 {
        return Duration::ZERO;
    }
    let mut raw = [0u8; 8];
    rand::fill(&mut raw);
    Duration::from_millis(u64::from_le_bytes(raw) % (span + 1))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn job(kind: &str, payload: serde_json::Value) -> EdgeJob {
        serde_json::from_value(serde_json::json!({
            "job_id": "ej_9f1c2d3e4a5b", "run_id": "etr_0123456789abcdef",
            "step_id": "doc_trang__device", "kind": kind, "payload": payload,
            "status": "queued", "timeout_at": "2026-12-31T00:00:00Z",
        }))
        .expect("a well-formed job")
    }

    fn replay(payload: serde_json::Value) -> EdgeJob {
        job("replay_web", payload)
    }

    const PACE: Pace = Pace {
        min_interval: Duration::from_millis(2_000),
        jitter: Duration::from_millis(2_000),
    };

    #[test]
    fn tab_is_absent_or_dedicated_and_nothing_else() {
        assert_eq!(read_tab(&replay(serde_json::json!({}))), Ok(None));
        assert_eq!(
            read_tab(&replay(serde_json::json!({"tab": "dedicated"}))),
            Ok(Some(DEDICATED_TAB))
        );
        for bad in [
            serde_json::json!("active"),
            serde_json::json!("Dedicated"),
            serde_json::json!(""),
            serde_json::json!(null),
            serde_json::json!(true),
            serde_json::json!({"kind": "dedicated"}),
        ] {
            assert_eq!(
                read_tab(&replay(serde_json::json!({"tab": bad}))),
                Err(BAD_TAB),
                "{bad}"
            );
        }
    }

    #[test]
    fn pace_is_two_whole_millisecond_counts_within_the_cap() {
        assert_eq!(read_pace(&replay(serde_json::json!({}))), Ok(None));
        assert_eq!(
            read_pace(&replay(
                serde_json::json!({"pace": {"min_interval_ms": 2000, "jitter_ms": 2000}})
            )),
            Ok(Some(PACE))
        );
        assert_eq!(
            read_pace(&replay(
                serde_json::json!({"pace": {"min_interval_ms": 0, "jitter_ms": 60000}})
            )),
            Ok(Some(Pace {
                min_interval: Duration::ZERO,
                jitter: Duration::from_millis(PACE_MAX_MS),
            }))
        );
        for bad in [
            serde_json::json!(null),
            serde_json::json!(2000),
            serde_json::json!({"min_interval_ms": 2000}),
            serde_json::json!({"jitter_ms": 2000}),
            serde_json::json!({"min_interval_ms": -1, "jitter_ms": 0}),
            serde_json::json!({"min_interval_ms": 1.5, "jitter_ms": 0}),
            serde_json::json!({"min_interval_ms": "2000", "jitter_ms": 0}),
            serde_json::json!({"min_interval_ms": 60001, "jitter_ms": 0}),
            serde_json::json!({"min_interval_ms": 0, "jitter_ms": 60001}),
            serde_json::json!({"min_interval_ms": 0, "jitter_ms": 0, "burst": 3}),
            serde_json::json!({"min_interval_ms": 0, "max_ms": 0}),
        ] {
            assert_eq!(
                read_pace(&replay(serde_json::json!({"pace": bad}))),
                Err(BAD_PACE),
                "{bad}"
            );
        }
    }

    #[test]
    fn replay_start_carries_tab_when_dedicated_and_never_pace() {
        let payload = |extra: serde_json::Value| {
            let mut value = serde_json::json!({
                "origin": "https://posts.example.test",
                "steps": [{"seq": 0, "action": "capture_page"}],
                "pace": {"min_interval_ms": 2000, "jitter_ms": 2000},
            });
            for (key, item) in extra.as_object().unwrap() {
                value[key] = item.clone();
            }
            replay(value)
        };
        let body =
            crate::job_kinds::extension_body(&payload(serde_json::json!({"tab": "dedicated"})))
                .expect("a valid job");
        // RED when `extension_body` stops forwarding it: the job takes over the
        // person's tab.
        assert_eq!(body["tab"], "dedicated");
        // The spacing is this host's business; the extension is never told.
        assert!(!body.contains_key("pace"));
        // Absent ⇒ the body is what it was before R-6.
        let plain =
            crate::job_kinds::extension_body(&payload(serde_json::json!({}))).expect("a valid job");
        assert!(!plain.contains_key("tab"));
        assert_eq!(
            crate::job_kinds::extension_body(&payload(serde_json::json!({"tab": "active"})))
                .unwrap_err(),
            BAD_TAB
        );
        assert_eq!(
            crate::job_kinds::extension_body(&payload(
                serde_json::json!({"pace": {"min_interval_ms": 120000, "jitter_ms": 0}})
            ))
            .unwrap_err(),
            BAD_PACE
        );
    }

    #[test]
    fn the_first_job_to_an_origin_starts_at_once() {
        let pacer = Pacer::default();
        let now = Instant::now();
        assert_eq!(
            pacer.reserve("https://a.test", PACE, now, Duration::from_millis(900)),
            now
        );
    }

    #[test]
    fn the_next_job_waits_min_interval_plus_its_jitter_draw() {
        let pacer = Pacer::default();
        let t0 = Instant::now();
        pacer.reserve("https://a.test", PACE, t0, Duration::ZERO);
        // 0.5 s later, a draw of 0.7 s: start at t0 + 2.0 + 0.7.
        let start = pacer.reserve(
            "https://a.test",
            PACE,
            t0 + Duration::from_millis(500),
            Duration::from_millis(700),
        );
        assert_eq!(start, t0 + Duration::from_millis(2_700));
        // A third one arriving at the same time queues after the second.
        let third = pacer.reserve(
            "https://a.test",
            PACE,
            t0 + Duration::from_millis(500),
            Duration::ZERO,
        );
        assert_eq!(third, t0 + Duration::from_millis(4_700));
    }

    #[test]
    fn a_job_after_a_long_pause_does_not_wait() {
        let pacer = Pacer::default();
        let t0 = Instant::now();
        pacer.reserve("https://a.test", PACE, t0, Duration::ZERO);
        let later = t0 + Duration::from_secs(30);
        assert_eq!(
            pacer.reserve("https://a.test", PACE, later, Duration::from_millis(1_500)),
            later
        );
    }

    #[test]
    fn another_origin_is_never_held_by_the_first() {
        let pacer = Pacer::default();
        let t0 = Instant::now();
        pacer.reserve("https://a.test", PACE, t0, Duration::ZERO);
        pacer.reserve("https://a.test", PACE, t0, Duration::ZERO);
        let t1 = t0 + Duration::from_millis(10);
        assert_eq!(
            pacer.reserve("https://b.test", PACE, t1, Duration::ZERO),
            t1
        );
    }

    #[test]
    fn a_draw_larger_than_the_jitter_is_capped_by_it() {
        let pacer = Pacer::default();
        let t0 = Instant::now();
        pacer.reserve("https://a.test", PACE, t0, Duration::ZERO);
        let start = pacer.reserve("https://a.test", PACE, t0, Duration::from_secs(50));
        assert_eq!(start, t0 + Duration::from_millis(4_000));
    }

    #[test]
    fn the_draw_stays_within_the_jitter() {
        assert_eq!(draw(Duration::ZERO), Duration::ZERO);
        for _ in 0..500 {
            assert!(draw(Duration::from_millis(3)) <= Duration::from_millis(3));
        }
    }

    #[tokio::test]
    async fn a_paced_replay_waits_for_its_turn_and_others_do_not() {
        // Real time, small numbers: the crate's tokio has no `test-util`.
        let pacer = Pacer::default();
        let paced = |ms: u64| {
            replay(serde_json::json!({
                "origin": "https://posts.example.test/p/1",
                "pace": {"min_interval_ms": ms, "jitter_ms": 0},
            }))
        };
        let begin = Instant::now();
        pacer.wait_for_turn(&paced(150)).await;
        assert!(
            begin.elapsed() < Duration::from_millis(100),
            "first job: no wait"
        );
        pacer.wait_for_turn(&paced(150)).await;
        assert!(
            begin.elapsed() >= Duration::from_millis(150),
            "second job: held"
        );

        // No pace, another kind, an unreadable pace, another origin: no wait.
        let before = Instant::now();
        pacer
            .wait_for_turn(&replay(
                serde_json::json!({"origin": "https://posts.example.test"}),
            ))
            .await;
        pacer
            .wait_for_turn(&job(
                "replay_test",
                serde_json::json!({
                    "origin": "https://posts.example.test",
                    "pace": {"min_interval_ms": 150, "jitter_ms": 0},
                }),
            ))
            .await;
        pacer.wait_for_turn(&paced(999_999)).await;
        pacer
            .wait_for_turn(&replay(serde_json::json!({
                "origin": "https://other.example.test",
                "pace": {"min_interval_ms": 150, "jitter_ms": 0},
            })))
            .await;
        assert!(before.elapsed() < Duration::from_millis(100));
    }
}
