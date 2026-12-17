//! One extension serves one job at a time — so a second job WAITS, it is not
//! refused.
//!
//! The extension holds a single job (`replay-job.ts`: a start while one is live
//! answers `busy`), and before this module a job that arrived while another
//! was running came back as `step_failed:busy`: a scheduled run that landed on
//! the person's own work simply failed. Now every job that needs the browser
//! takes a turn on its Chrome profile ([`ProfileSlot`]) first:
//!
//! * **Per profile.** Two profiles are two extensions; their jobs run side by
//!   side, as they always could. Jobs for one profile run one after another, in
//!   the order they arrived.
//! * **Bounded.** At most [`MAX_WAITING`] jobs wait per profile (beyond that the
//!   job is [`QUEUE_FULL`]), and none waits longer than [`MAX_WAIT`] or past its
//!   own `timeout_at` ([`QUEUE_TIMEOUT`]). Both are degraded reasons a person can
//!   clear with "Chạy lại", never a silent drop.
//! * **The turn is held for the whole job** — including a pause for the
//!   person's confirmation (R-13) or for a code they type: the browser is
//!   theirs until that job ends, so nothing is slipped in beside it.
//!
//! Everything here is in this process and in memory; the list the window shows
//! ([`JobQueue::list`]) is what this host knows, nothing the server told it.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::Serialize;
use tokio::sync::{OwnedSemaphorePermit, Semaphore};

use crate::contracts::EdgeJob;
use crate::jobs::payload;
use crate::profiles::ProfileSlot;

/// Most jobs that may wait for one profile; the next one is [`QUEUE_FULL`].
pub const MAX_WAITING: usize = 5;

/// Longest a job waits for its turn (also bounded by its own `timeout_at`).
pub const MAX_WAIT: Duration = Duration::from_secs(10 * 60);

/// `degrade_reason` when a job waited out [`MAX_WAIT`] (or its deadline).
pub const QUEUE_TIMEOUT: &str = "queue_timeout";

/// `degrade_reason` when [`MAX_WAITING`] jobs were already waiting.
pub const QUEUE_FULL: &str = "queue_full";

/// Suffix the server's compiler gives a device step; the person knows the step
/// without it (same as `jobs::notice`).
const DEVICE_STEP_SUFFIX: &str = "__device";

/// What the list says about one job.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct QueueItem {
    pub job_id: String,
    /// The step, as the person knows it.
    pub label: String,
    /// Host of the site the job works on, when the job names one.
    pub site: Option<String>,
    pub state: ItemState,
    /// 1-based place among the jobs waiting for the same profile.
    pub position: Option<usize>,
    /// The job is stopped on a step only the person can do (a code on the page).
    pub waiting_for_person: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ItemState {
    Running,
    Waiting,
}

/// What a job is called in the list.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JobInfo {
    pub job_id: String,
    pub label: String,
    pub site: Option<String>,
}

impl JobInfo {
    pub fn of(job: &EdgeJob) -> Self {
        let step = job.step_id.as_str();
        let site = job
            .payload
            .get(payload::ORIGIN)
            .and_then(|v| v.as_str())
            .and_then(|origin| url::Url::parse(origin).ok())
            .and_then(|url| url.host_str().map(str::to_string));
        Self {
            job_id: job.job_id.as_str().to_string(),
            label: step
                .strip_suffix(DEVICE_STEP_SUFFIX)
                .unwrap_or(step)
                .to_string(),
            site,
        }
    }
}

#[derive(Debug)]
struct Entry {
    info: JobInfo,
    slot: ProfileSlot,
    state: ItemState,
    waiting_for_person: bool,
}

#[derive(Debug, Default)]
struct State {
    /// In arrival order, which is also the order turns are given.
    entries: Vec<Entry>,
    slots: HashMap<ProfileSlot, Arc<Semaphore>>,
}

/// The queue of a machine's browser jobs. Cheap to clone; clones share state.
#[derive(Debug, Clone, Default)]
pub struct JobQueue {
    state: Arc<Mutex<State>>,
}

/// A job's turn. Holding it holds the profile; dropping it (the job ended, or
/// its task was aborted) gives the profile to the next job.
#[derive(Debug)]
pub struct Turn {
    state: Arc<Mutex<State>>,
    job_id: String,
    _permit: OwnedSemaphorePermit,
}

impl Drop for Turn {
    fn drop(&mut self) {
        remove(&self.state, &self.job_id);
    }
}

/// An entry that is still waiting: removed on drop unless it got its turn.
struct LeaveLine<'a> {
    state: &'a Mutex<State>,
    job_id: &'a str,
    armed: bool,
}

impl Drop for LeaveLine<'_> {
    fn drop(&mut self) {
        if self.armed {
            remove(self.state, self.job_id);
        }
    }
}

fn remove(state: &Mutex<State>, job_id: &str) {
    state
        .lock()
        .expect("job queue poisoned")
        .entries
        .retain(|entry| entry.info.job_id != job_id);
}

impl JobQueue {
    /// Waits for `job`'s turn on `slot`, for at most [`MAX_WAIT`] and never past
    /// the job's own deadline.
    pub async fn acquire(&self, job: &EdgeJob, slot: &ProfileSlot) -> Result<Turn, &'static str> {
        let until_deadline = (job.timeout_at - chrono::Utc::now())
            .to_std()
            .unwrap_or(Duration::ZERO);
        self.acquire_within(slot, JobInfo::of(job), MAX_WAIT.min(until_deadline))
            .await
    }

    /// [`Self::acquire`] with the wait given, so a test needs no long sleeps.
    pub async fn acquire_within(
        &self,
        slot: &ProfileSlot,
        info: JobInfo,
        max_wait: Duration,
    ) -> Result<Turn, &'static str> {
        let job_id = info.job_id.clone();
        let semaphore = {
            let mut state = self.state.lock().expect("job queue poisoned");
            let semaphore = state
                .slots
                .entry(slot.clone())
                .or_insert_with(|| Arc::new(Semaphore::new(1)))
                .clone();
            let waiting = state
                .entries
                .iter()
                .filter(|e| &e.slot == slot && e.state == ItemState::Waiting)
                .count();
            // Someone holds the profile AND the line is full: refuse now rather
            // than let a runaway schedule pile up hours of work.
            if semaphore.available_permits() == 0 && waiting >= MAX_WAITING {
                return Err(QUEUE_FULL);
            }
            state.entries.push(Entry {
                info,
                slot: slot.clone(),
                state: ItemState::Waiting,
                waiting_for_person: false,
            });
            semaphore
        };
        // Takes the entry out again if this future is dropped while waiting (the
        // job's task aborted by a revoke) or gives up, so no job is left listed.
        let mut line = LeaveLine {
            state: &self.state,
            job_id: &job_id,
            armed: true,
        };
        match tokio::time::timeout(max_wait, semaphore.acquire_owned()).await {
            Ok(Ok(permit)) => {
                line.armed = false; // the `Turn` removes it from now on
                if let Some(entry) = self
                    .state
                    .lock()
                    .expect("job queue poisoned")
                    .entries
                    .iter_mut()
                    .find(|e| e.info.job_id == job_id)
                {
                    entry.state = ItemState::Running;
                }
                Ok(Turn {
                    state: self.state.clone(),
                    job_id: job_id.clone(),
                    _permit: permit,
                })
            }
            // Timed out (the semaphore is never closed): `line` leaves the queue.
            _ => Err(QUEUE_TIMEOUT),
        }
    }

    /// Everything running or waiting, running first within each profile.
    pub fn list(&self) -> Vec<QueueItem> {
        let state = self.state.lock().expect("job queue poisoned");
        let mut placed: HashMap<&ProfileSlot, usize> = HashMap::new();
        state
            .entries
            .iter()
            .map(|entry| {
                let position = (entry.state == ItemState::Waiting).then(|| {
                    let n = placed.entry(&entry.slot).or_insert(0);
                    *n += 1;
                    *n
                });
                QueueItem {
                    job_id: entry.info.job_id.clone(),
                    label: entry.info.label.clone(),
                    site: entry.info.site.clone(),
                    state: entry.state,
                    position,
                    waiting_for_person: entry.waiting_for_person,
                }
            })
            .collect()
    }

    /// The jobs a browser is working on, with its profile.
    pub fn running(&self) -> Vec<(String, ProfileSlot)> {
        let state = self.state.lock().expect("job queue poisoned");
        state
            .entries
            .iter()
            .filter(|entry| entry.state == ItemState::Running)
            .map(|entry| (entry.info.job_id.clone(), entry.slot.clone()))
            .collect()
    }

    /// The profile a queued job runs in — where `replay.continue` must go.
    pub fn slot_of(&self, job_id: &str) -> Option<ProfileSlot> {
        self.with_entry(job_id, |entry| entry.slot.clone())
    }

    /// `(site, label)` of a job this host holds; `None` for any other id, so a
    /// frame naming a job that is not here changes nothing.
    pub fn describe(&self, job_id: &str) -> Option<(Option<String>, String)> {
        self.with_entry(job_id, |entry| {
            (entry.info.site.clone(), entry.info.label.clone())
        })
    }

    /// Marks a RUNNING job as stopped on the person (or not any more). A job
    /// that is not running here is left alone.
    pub fn set_waiting_for_person(&self, job_id: &str, waiting: bool) {
        if let Some(entry) = self
            .state
            .lock()
            .expect("job queue poisoned")
            .entries
            .iter_mut()
            .find(|e| e.info.job_id == job_id && e.state == ItemState::Running)
        {
            entry.waiting_for_person = waiting;
        }
    }

    fn with_entry<T>(&self, job_id: &str, read: impl FnOnce(&Entry) -> T) -> Option<T> {
        self.state
            .lock()
            .expect("job queue poisoned")
            .entries
            .iter()
            .find(|e| e.info.job_id == job_id)
            .map(read)
    }
}

/// `device_queue` — what this machine is running and what waits for its
/// browser. Everything in it is this host's own: no call to the core, so it
/// answers even offline.
#[tauri::command]
pub fn device_queue(state: tauri::State<'_, crate::HostState>) -> serde_json::Value {
    serde_json::json!({ "items": state.device().queue().list() })
}

/// `device_job_continue` — "Tôi đã nhập xong": the person typed the code the
/// page asked for, so the job that stopped for it carries on.
///
/// Only a job this host holds can be continued (an id it does not know is
/// refused), and the extension checks the id again against the job it is
/// waiting on. Nothing about the code travels: the person typed it into the page.
#[tauri::command]
pub async fn device_job_continue(
    state: tauri::State<'_, crate::HostState>,
    job_id: String,
) -> Result<serde_json::Value, crate::IpcError> {
    let job_id = crate::http::safe_id("job_id", &job_id)?;
    let device = state.device();
    let slot = device
        .queue()
        .slot_of(&job_id)
        .ok_or_else(|| crate::IpcError::InvalidRequest("job_not_waiting".into()))?;
    let mut body = serde_json::Map::new();
    body.insert("job_id".into(), serde_json::json!(job_id));
    let answer = device
        .bridge()
        .request_in(&slot, "replay.continue", body)
        .await?;
    match answer.str_field("status") {
        Some("continued") => {
            device.queue().set_waiting_for_person(&job_id, false);
            Ok(serde_json::json!({ "status": "continued" }))
        }
        other => Err(crate::IpcError::InvalidRequest(format!(
            "continue_failed:{}",
            answer.str_field("reason").or(other).unwrap_or("no_status")
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn info(id: &str) -> JobInfo {
        JobInfo {
            job_id: id.into(),
            label: format!("buoc-{id}"),
            site: Some("portal.test".into()),
        }
    }

    const LONG: Duration = Duration::from_secs(30);
    const SHORT: Duration = Duration::from_millis(40);

    /// Lets spawned tasks run until the queue shows `count` entries.
    async fn until_listed(queue: &JobQueue, count: usize) {
        for _ in 0..200 {
            if queue.list().len() == count {
                return;
            }
            tokio::task::yield_now().await;
        }
        panic!("the queue never listed {count} jobs: {:?}", queue.list());
    }

    #[tokio::test]
    async fn a_second_job_waits_for_the_first_and_runs_when_it_ends() {
        let queue = JobQueue::default();
        let first = queue
            .acquire_within(&ProfileSlot::Default, info("a"), LONG)
            .await
            .expect("the first job runs at once");
        let later = queue.clone();
        let second = tokio::spawn(async move {
            later
                .acquire_within(&ProfileSlot::Default, info("b"), LONG)
                .await
                .map(|turn| turn.job_id.clone())
        });
        until_listed(&queue, 2).await;
        let listed = queue.list();
        assert_eq!(listed[0].state, ItemState::Running);
        assert_eq!(
            (listed[1].state, listed[1].position),
            (ItemState::Waiting, Some(1))
        );
        assert!(
            !second.is_finished(),
            "it must wait, not run beside the first"
        );

        drop(first);
        assert_eq!(second.await.unwrap(), Ok("b".to_string()));
        assert!(queue.list().is_empty(), "a finished job leaves the list");
    }

    #[tokio::test]
    async fn another_profile_is_not_held_up() {
        let queue = JobQueue::default();
        let _default = queue
            .acquire_within(&ProfileSlot::Default, info("a"), LONG)
            .await
            .unwrap();
        let isolated = queue
            .acquire_within(&ProfileSlot::Isolated("k".into()), info("b"), SHORT)
            .await;
        assert!(isolated.is_ok(), "two profiles are two extensions");
    }

    #[tokio::test]
    async fn waiting_too_long_is_a_named_reason_and_leaves_the_line() {
        let queue = JobQueue::default();
        let _held = queue
            .acquire_within(&ProfileSlot::Default, info("a"), LONG)
            .await
            .unwrap();
        let late = queue
            .acquire_within(&ProfileSlot::Default, info("b"), SHORT)
            .await;
        assert_eq!(late.err(), Some(QUEUE_TIMEOUT));
        assert_eq!(queue.list().len(), 1, "only the running job is left");
    }

    #[tokio::test]
    async fn a_full_line_refuses_at_once() {
        let queue = JobQueue::default();
        let _held = queue
            .acquire_within(&ProfileSlot::Default, info("run"), LONG)
            .await
            .unwrap();
        let mut waiters = Vec::new();
        for n in 0..MAX_WAITING {
            let q = queue.clone();
            waiters.push(tokio::spawn(async move {
                q.acquire_within(&ProfileSlot::Default, info(&format!("w{n}")), LONG)
                    .await
                    .map(|_| ())
            }));
        }
        until_listed(&queue, 1 + MAX_WAITING).await;
        let refused = queue
            .acquire_within(&ProfileSlot::Default, info("one-too-many"), LONG)
            .await;
        assert_eq!(refused.err(), Some(QUEUE_FULL));
        assert_eq!(
            queue.list().len(),
            1 + MAX_WAITING,
            "the refused job never joined"
        );
        for waiter in waiters {
            waiter.abort();
        }
    }

    #[tokio::test]
    async fn a_job_the_host_does_not_hold_is_unknown() {
        let queue = JobQueue::default();
        let turn = queue
            .acquire_within(&ProfileSlot::Default, info("a"), LONG)
            .await
            .unwrap();
        assert_eq!(queue.slot_of("a"), Some(ProfileSlot::Default));
        assert_eq!(
            queue.describe("a"),
            Some((Some("portal.test".into()), "buoc-a".into()))
        );
        assert_eq!(queue.slot_of("forged"), None);
        assert_eq!(queue.describe("forged"), None);

        queue.set_waiting_for_person("a", true);
        queue.set_waiting_for_person("forged", true); // changes nothing
        assert!(queue.list()[0].waiting_for_person);
        queue.set_waiting_for_person("a", false);
        assert!(!queue.list()[0].waiting_for_person);
        drop(turn);
        assert_eq!(queue.slot_of("a"), None);
    }
}
