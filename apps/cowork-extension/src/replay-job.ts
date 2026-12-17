/**
 * The replay instructions: `replay.start` (optionally stopping before the
 * commit step) and `replay.resume` (spec mcp-enablement R-13). Moved out of
 * `sw.ts`, which keeps the one `live` job and hands this module accessors.
 *
 * Every instruction answers exactly once, on its own id:
 *
 * * `replay.start` without `stop_before_seq` — as before: attach, run, release,
 *   answer the outcome.
 * * `replay.start` with `stop_before_seq` — run up to (not including) the first
 *   step whose `seq >= stop_before_seq`, answer `paused` with the values that
 *   were filled, and KEEP the debugger attached so the person's decision lands
 *   on the very form that was filled.
 * * `replay.resume` — run the held steps from the stop step on, release, answer
 *   the outcome; with nothing held, `not_paused`.
 *
 * A paused session belongs to the job that started it (`job_id`). A resume —
 * or a cancel — naming another job never touches it (`paused_job_mismatch`):
 * the approval the host verified is bound to ONE job, and resuming whatever
 * happens to be paused would submit a different job's form on it.
 */
import {
  type CdpSession,
  activeTabId,
  attachJobWindow,
  attachTab,
  bringTabToFront,
  withPopups,
} from "./cdp";
import type { ChunkSink } from "./capture-native";
import { chromeDownloadWatcher } from "./downloads";
import {
  type AccountCheck,
  readCapture,
  readChecks,
  readParams,
  readStopBeforeSeq,
  readTab,
  readTestMode,
} from "./host-input";
import { unboundCheck } from "./account-check";
import { type FailureEvidence, captureFailure } from "./screenshot";
import type { HostMessage } from "./native";
import {
  type PersonAnswer,
  type PersonRequest,
  type ReplayOutcome,
  type ReplayPause,
  describe,
  replay,
  replayUntil,
  resumeReplay,
} from "./replay";
import { parseSteps, type Step } from "./steps";
import { type JobProgress, advance, progressOf } from "./popup-status";

/**
 * How long a paused session is held for the person's decision: 15 minutes,
 * the host's maximum wait for that decision (the host caps its own wait to the
 * same bound). Past it nobody will resume, so the debugger is detached rather
 * than left on the tab; a late `replay.resume` then answers `not_paused`.
 */
export const PAUSED_SESSION_MAX_MS = 15 * 60 * 1000;

/** The replay jobs `sw.ts` may hold in `live`. */
export type ReplayLive =
  | { kind: "replay"; session: CdpSession; progress?: JobProgress }
  | {
      kind: "replay_paused";
      /** For the toolbar popup (#2658): where the first half stopped. */
      progress?: JobProgress;
      /** The job that started (and alone may resume or cancel) this session. */
      jobId: string;
      session: CdpSession;
      steps: Step[];
      dynamicParams: Record<string, string>;
      /** Account checks still to run after the resume (R-8). */
      checks: AccountCheck[];
      /** The start's `capture: "native"` (R-18): the resumed half sends chunks too. */
      nativeCapture: boolean;
      /** Where to go on from, with the first half's counts / result / download. */
      held: ReplayPause;
      /** Detaches at [`PAUSED_SESSION_MAX_MS`]; cleared on resume/cancel/loss. */
      timer: ReturnType<typeof setTimeout>;
    };

/** What `sw.ts` lends this module: its `live` slot, `release` and `send`. */
export type ReplayJobHost = {
  current(): { kind: string } | undefined;
  hold(next: ReplayLive): void;
  release(): Promise<void>;
  send(type: "replay.done" | "replay.event" | "replay.chunk", id: string, body: Record<string, unknown>): void;
};

/** A start that has no session yet: a cancel finds nothing to release, so it marks this. */
type Attaching = { jobId: string | undefined; cancelled: boolean };
let attaching: Attaching | undefined;

/** `replay.cancel` for a job still attaching to its tab: it ends before its first step. */
export function cancelAttaching(message: HostMessage): void {
  const named = readJobId(message.job_id);
  if (attaching && (named === undefined || named === attaching.jobId)) {
    attaching.cancelled = true;
  }
}

/**
 * `replay.start {steps, dynamic_params?, stop_before_seq?, checks?, test_mode?,
 * screenshot_on_failure?, tab?, capture?}`. With `test_mode` (spec
 * teach-recorded-workflow-e2e R-6) `stop_before_seq` is where the test ENDS,
 * never a pause. With `tab: "dedicated"` (spec cowork-sheet-row-enrich R-6) the
 * job runs in a window of its own, closed when the session is released;
 * without it, in the active tab. With `capture: "native"` (R-18) a
 * `capture_page` sends the page as `replay.chunk` frames on this id before the
 * `replay.done` that names it (`capture`), instead of a Chrome download.
 */
export async function startReplay(host: ReplayJobHost, message: HostMessage, id: string): Promise<void> {
  if (host.current()) {
    host.send("replay.done", id, { status: "failed", reason: "busy" });
    return;
  }
  let steps: Step[];
  try {
    steps = parseSteps(message.steps);
  } catch (error) {
    host.send("replay.done", id, { status: "failed", reason: describe(error) });
    return;
  }
  const stopBeforeSeq = readStopBeforeSeq(message.stop_before_seq);
  if (stopBeforeSeq === null) {
    host.send("replay.done", id, { status: "failed", reason: "invalid_stop_before_seq" });
    return;
  }
  const testMode = readTestMode(message.test_mode);
  const checks = readChecks(message.checks);
  if (testMode === null || checks === null) {
    // Fail closed: an unreadable test flag could run a submit, an unreadable
    // check could download from the wrong account.
    host.send("replay.done", id, { status: "failed", reason: testMode === null ? "invalid_test_mode" : "invalid_checks" });
    return;
  }
  const tab = readTab(message.tab);
  if (tab === null) {
    // Fail closed: an unreadable `tab` must not fall back to the person's tab.
    host.send("replay.done", id, { status: "failed", reason: "invalid_tab" });
    return;
  }
  const capture = readCapture(message.capture);
  if (capture === null) {
    // Fail closed, like `tab`: an unreadable capture mode is not "the old one".
    host.send("replay.done", id, { status: "failed", reason: "invalid_capture" });
    return;
  }
  const unbound = unboundCheck(steps, checks);
  if (unbound !== null) {
    host.send("replay.done", id, { status: "failed", reason: `account_check_unbound:${unbound}` });
    return;
  }
  const jobId = readJobId(message.job_id);
  if (stopBeforeSeq !== undefined && !testMode && jobId === undefined) {
    // A pause nobody can be bound to could be resumed by any job's approval.
    host.send("replay.done", id, { status: "failed", reason: "invalid_job_id" });
    return;
  }
  // No `download_dir` is read: the host stopped sending one (AD-1 — an
  // extension cannot point Chrome at a folder), and it is the host that
  // verifies the downloaded file and moves it into the granted folder.
  const dynamicParams = readParams(message.dynamic_params);

  let session: CdpSession;
  const start: Attaching = { jobId, cancelled: false };
  attaching = start;
  try {
    // `withPopups` starts watching for tabs the page opens NOW: the popup is
    // created by a click that comes before the `new_page` step.
    session = withPopups(tab === undefined ? await attachTab(await activeTabId()) : await attachJobWindow());
  } catch (error) {
    host.send("replay.done", id, { status: "failed", reason: describe(error) });
    return;
  } finally {
    if (attaching === start) {
      attaching = undefined;
    }
  }
  if (start.cancelled) {
    await session.detach();
    host.send("replay.done", id, { status: "failed", reason: "cancelled" });
    return;
  }
  const progress = progressOf(steps);
  const job: ReplayLive = { kind: "replay", session, progress };
  host.hold(job);

  // The watcher is created BEFORE the steps run: a fast download must not
  // complete before anything is listening for it.
  const options = {
    steps,
    dynamicParams,
    checks,
    downloads: chromeDownloadWatcher(),
    captureChunks: capture ? chunkSink(host, id) : undefined,
    onProgress: (event: { seq: number; action: string }) => {
      advance(progress, steps, event.seq);
      host.send("replay.event", id, event);
    },
    // A test replay has nobody to wait for: it never runs past the commit point.
    waitForPerson: testMode ? undefined : personWaiter(host, id, jobId),
  };
  if (testMode) {
    // R-6: stop before the commit point and hand the session back — a test is
    // never paused for a decision, so nothing can resume it into a submit.
    const outcome = await replay(session, { ...options, testMode, testStopBeforeSeq: stopBeforeSeq });
    const evidence = message.screenshot_on_failure === true ? await captureFailure(session, outcome) : {};
    await finish(host, id, { ...outcome, ...evidence });
    return;
  }
  if (stopBeforeSeq === undefined) {
    await finish(host, id, await replay(session, options));
    return;
  }
  const outcome = await replayUntil(session, options, stopBeforeSeq);
  if (outcome.status !== "paused") {
    await finish(host, id, outcome);
    return;
  }
  if (host.current() !== job) {
    // Cancelled or cut while the last step settled: there is no session left
    // to hold, so claiming `paused` would be false.
    host.send("replay.done", id, { status: "failed", reason: "paused_session_lost" });
    return;
  }
  const paused: ReplayLive = {
    kind: "replay_paused",
    jobId: jobId as string,
    progress,
    session,
    steps,
    dynamicParams,
    checks,
    nativeCapture: capture !== undefined,
    held: outcome,
    timer: setTimeout(() => {
      if (host.current() === paused) {
        void host.release();
      }
    }, PAUSED_SESSION_MAX_MS),
  };
  host.hold(paused);
  // Exactly these four members: the resume index, partial result and download
  // stay here until the run ends.
  host.send("replay.done", id, {
    status: "paused",
    filled: outcome.filled,
    steps_run: outcome.steps_run,
    steps_skipped: outcome.steps_skipped,
  });
}

/** `replay.resume {job_id}` — only the job that paused the session resumes it. */
export async function resumeReplayJob(host: ReplayJobHost, message: HostMessage, id: string): Promise<void> {
  const current = host.current();
  if (current?.kind !== "replay_paused") {
    host.send("replay.done", id, { status: "failed", reason: "not_paused" });
    return;
  }
  const paused = current as Extract<ReplayLive, { kind: "replay_paused" }>;
  if (readJobId(message.job_id) !== paused.jobId) {
    host.send("replay.done", id, { status: "failed", reason: PAUSED_JOB_MISMATCH });
    return;
  }
  clearTimeout(paused.timer);
  // Running again: a second resume now answers `not_paused`, a start `busy`.
  const progress = paused.progress ?? progressOf(paused.steps);
  host.hold({ kind: "replay", session: paused.session, progress });
  const outcome = await resumeReplay(
    paused.session,
    {
      steps: paused.steps,
      dynamicParams: paused.dynamicParams,
      checks: paused.checks,
      waitForPerson: personWaiter(host, id, paused.jobId),
      // Fresh, and created BEFORE the submit step runs (same race as a start).
      downloads: chromeDownloadWatcher(),
      // Chunks go under the id whose `replay.done` will carry `capture`.
      captureChunks: paused.nativeCapture ? chunkSink(host, id) : undefined,
      onProgress: (event) => {
        advance(progress, paused.steps, event.seq);
        host.send("replay.event", id, event);
      },
    },
    paused.held,
  );
  await finish(host, id, outcome);
}

/**
 * How long the extension waits for the person to type a code: a little under
 * the host's own 15-minute cap on any request (`bridge::REQUEST_TIMEOUT`), so
 * it is the extension that reports "nobody answered", with a reason, rather
 * than the host timing the request out blind.
 */
export const PERSON_WAIT_MAX_MS = 14 * 60 * 1000;

/** The one job that is waiting on the person right now, if any. */
type PersonWait = { jobId: string | undefined; settle(answer: PersonAnswer): void };
let personWait: PersonWait | undefined;

/** Ends a wait for the person with `cancelled` — a cancel, a lost session, a closed host port. */
export function cancelPersonWait(): void {
  personWait?.settle("cancelled");
}

/**
 * The replay's way of asking the person (`ReplayOptions.waitForPerson`): raise
 * their tab, tell the host with a `replay.event` (which turns it into a
 * notification), and wait for `replay.continue` — bounded. The value they type
 * goes into the page; it never passes through here.
 */
function personWaiter(
  host: ReplayJobHost,
  id: string,
  jobId: string | undefined,
): (request: PersonRequest) => Promise<PersonAnswer> {
  return async (request) => {
    await bringTabToFront(request.tabId);
    return new Promise<PersonAnswer>((resolve) => {
      const entry: PersonWait = {
        jobId,
        settle: (answer) => {
          clearTimeout(timer);
          if (personWait === entry) {
            personWait = undefined;
          }
          resolve(answer);
        },
      };
      const timer = setTimeout(() => entry.settle("timeout"), PERSON_WAIT_MAX_MS);
      personWait = entry;
      host.send("replay.event", id, {
        seq: request.seq,
        action: "manual_input",
        state: "manual_input",
        reason: request.reason,
        ...(jobId === undefined ? {} : { job_id: jobId }),
      });
    });
  };
}

/** `replay.continue {job_id}` — the person typed the code; only the waiting job is released. */
export async function continueReplayJob(host: ReplayJobHost, message: HostMessage, id: string): Promise<void> {
  if (!personWait) {
    host.send("replay.done", id, { status: "failed", reason: "not_waiting" });
    return;
  }
  if (personWait.jobId !== readJobId(message.job_id)) {
    host.send("replay.done", id, { status: "failed", reason: PAUSED_JOB_MISMATCH });
    return;
  }
  personWait.settle("continue");
  host.send("replay.done", id, { status: "continued" });
}

/** A paused session is held for another job than the one named. */
export const PAUSED_JOB_MISMATCH = "paused_job_mismatch";

/**
 * `true` when `replay.cancel` does not name the paused job — another job, or no
 * job at all (review Pass 2: a paused session is ended only by its own job,
 * exactly as `replay.resume` is bound).
 */
export function cancelNamesAnotherJob(current: { kind: string } | undefined, message: HostMessage): boolean {
  if (current?.kind !== "replay_paused") {
    return false;
  }
  return readJobId(message.job_id) !== (current as Extract<ReplayLive, { kind: "replay_paused" }>).jobId;
}

/** `replay.chunk {index,total,data}` under the request `id` (H12 §2), in call order. */
function chunkSink(host: ReplayJobHost, id: string): ChunkSink {
  return (chunk) => host.send("replay.chunk", id, chunk);
}

function readJobId(raw: unknown): string | undefined {
  return typeof raw === "string" && raw.length > 0 ? raw : undefined;
}

async function finish(host: ReplayJobHost, id: string, outcome: ReplayOutcome & FailureEvidence): Promise<void> {
  await host.release();
  host.send("replay.done", id, { ...outcome });
}
