/**
 * Replaying taught steps in the person's own session (DE O-3, O-4).
 *
 * The session is theirs, so the sign-in is not replayed: everything up to
 * `__login_phase_end` is skipped ([`replayStartIndex`]) and the steps that
 * matter run against a page that is already authenticated. That is the whole
 * point of bringing your own tab — no password on the server, no OTP to
 * automate.
 *
 * Three rules this module exists to hold:
 *
 * * **A session that has lapsed stops the job, it does not fail it.**
 *   [`detectLogin`] looks for a password field, an OTP field or a sign-in URL
 *   after every navigation and before every interaction; when it finds one the
 *   outcome is `login_required` with the system's name, which the host turns
 *   into "Cần đăng nhập …" and a job the person can resume. A "capture-only"
 *   recording ([`isCaptureOnly`]) is exempt: it acts on nothing, and the server
 *   checks the page it saved (spec cowork-sheet-row-enrich H1).
 * * **An action this build cannot replay faithfully is refused, not improvised.**
 *   `screenshot` (server browser only, spec recording-screenshot-evidence R-9)
 *   ends the attempt with a named reason BEFORE any step runs
 *   ([`firstUnreplayable`]) — never half a job, then a stop.
 * * **What only the person can do is theirs.** A code field the page shows in
 *   the middle of the flow (`detectLogin().manualInput`), a recorded secret
 *   field with nothing to type, and a `wait_manual` step all stop the run and
 *   ask ([`ReplayOptions.waitForPerson`]); the code is typed into the page and
 *   never passes through here. A popup (`new_page`) is driven only if it opens
 *   on an origin the recording itself went to ([`allowedPageOrigins`]).
 * * **Nothing about the page leaves the machine — except what was recorded to.**
 *   The outcome carries a status, a local description of the file that was
 *   downloaded, or a reason — never a URL with a session token in it. Page
 *   content leaves only where a step was recorded to send it: the visible text
 *   of a `read_text` element (spec mcp-enablement R-8), returned as
 *   `result[result_field]`, capped at [`MAX_READ_TEXT_CHARS`], and the HTML a
 *   `capture_page` step saves as a download (`capture.ts`, H1) or sends as
 *   chunks over native messaging (`capture-native.ts`, R-18). The host
 *   uploads both through the job's presigned PUT; neither is logged here or
 *   there. The downloaded file's path goes to the **host on this machine**
 *   (which verifies and moves it); it is not part of what the host reports.
 *
 * A write step that commits a form (spec mcp-enablement R-13) is split in two:
 * [`replayUntil`] stops BEFORE the commit step and reports what was filled (a
 * sensitive value as `null`), and [`resumeReplay`] runs the rest once the
 * person has decided. Both go through the one loop, [`runSteps`].
 */
import { type CdpSession, sleep, waitForEvent } from "./cdp";
import { saveArtifact } from "./artifact";
import type { CaptureDescriptor, ChunkSink } from "./capture-native";
import type { CompletedDownload, DownloadWatcher } from "./downloads";
import { watchPageActivity } from "./actionable";
import { type AccountCheck, type AccountMismatch, runAccountChecks } from "./account-check";
import { detectLogin } from "./login";
import {
  type Step,
  allowedPageOrigins,
  firstUnreplayable,
  isCaptureOnly,
  replayStartIndex,
  resolveValue,
  stepTimeoutMs,
} from "./steps";

import { act, describe, readText } from "./replay-act";
import { type Page, type PersonAnswer, type PersonRequest, askPerson, fieldPresent, openPopup } from "./replay-pages";

export { resolverSource } from "./locate";
export { MAX_READ_TEXT_CHARS, describe, normalizeReadText } from "./replay-act";
export type { PersonAnswer, PersonRequest } from "./replay-pages";
export { LOGIN_URL_HINTS, type LoginCheck, detectLogin, systemName } from "./login";

/** What a replay produced. Mirrors what the host's `read_extension_outcome` reads. */
export type ReplayOutcome =
  | {
      status: "success";
      /** The file Chrome wrote, for the host to verify and move (AD-1). */
      download?: CompletedDownload;
      /** The page sent as `replay.chunk` frames (R-18); never with `download`. */
      capture?: CaptureDescriptor;
      steps_run: number;
      steps_skipped: number;
      /** `{result_field: text}` — present only when a `read_text` step ran (R-8). */
      result?: Record<string, string>;
      /** Test mode (R-6): the seq of the submit step the run stopped BEFORE. */
      stopped_before_seq?: number;
    }
  /** `at_seq`: the step the sign-in page was found before (R-6 per-step report). */
  | { status: "login_required"; system?: string; at_seq?: number }
  | AccountMismatch
  /**
   * The page needs the person (a one-time code typed on the page itself) and
   * they did not answer in time. Not a lapsed session: they are signed in.
   */
  | { status: "manual_input_required"; system?: string; at_seq?: number }
  /** `failed_step_seq`: the step that failed, when one did (R-6 "đúng bước số N"). */
  | { status: "failed"; reason: string; failed_step_seq?: number };

/** One form value the first half typed or selected (R-13); `null` when sensitive. */
export type FilledValue = { seq: number; value: string | null };

/**
 * A replay stopped BEFORE the commit step (spec mcp-enablement R-13): what was
 * filled, for the person to confirm, and everything a resume needs. Only
 * `status`, `filled`, `steps_run`, `steps_skipped` go to the host.
 */
export type ReplayPause = {
  status: "paused";
  /** Index (into `steps`) of the step the replay stopped before: resume runs it first. */
  nextIndex: number;
  filled: FilledValue[];
  steps_run: number;
  steps_skipped: number;
  result?: Record<string, string>;
  download?: CompletedDownload;
  capture?: CaptureDescriptor;
  /** Popups open at the stop, by `page_index` — kept for the resume, never sent. */
  popups?: ReadonlyMap<number, CdpSession>;
};

export type ReplayOptions = {
  /**
   * Asks the person to do something only they can (a one-time code typed on the
   * page) and resolves when they answer. Absent (a test replay, nobody to ask):
   * the step ends the run as `login_required`, as before.
   */
  waitForPerson?: (request: PersonRequest) => Promise<PersonAnswer>;
  steps: readonly Step[];
  /** Values the server resolved for `${placeholder}` inputs. */
  dynamicParams?: Readonly<Record<string, string>>;
  /** Where downloads are observed. Injected so this module is testable. */
  downloads?: DownloadWatcher;
  /** Host said `capture: "native"` (R-18): `capture_page` posts its chunks here. */
  captureChunks?: ChunkSink;
  /** Called per step, so a long replay reports progress. */
  onProgress?: (progress: { seq: number; action: string }) => void;
  /** Account checks bound to recorded steps (R-8 of teach-recorded-workflow-e2e). */
  checks?: readonly AccountCheck[];
  /**
   * Test replay (R-6): never run a submit. The run ends as a success BEFORE
   * `testStopBeforeSeq`, the commit point the server named (spec mcp-enablement
   * R-13: explicit, never inferred here — a `submits` marker on a search
   * button is not a commit). Nothing is held for a resume: a test never
   * continues past that point.
   */
  testMode?: boolean;
  testStopBeforeSeq?: number;
};

/** Actions this build replays. Anything else is refused by name. */
export const REPLAYABLE_ACTIONS = [
  "navigate",
  "click",
  "input",
  "select",
  "hover",
  "wait",
  "download",
  "read_text",
  "capture_page",
  "wait_manual",
  "new_page",
  "close_page",
] as const;

/** How long to wait for a page load after a navigation. */
export const LOAD_TIMEOUT_MS = 60_000;

/** How long to wait for a download to finish. */
export const DOWNLOAD_TIMEOUT_MS = 180_000;

/**
 * Runs the steps. Never throws: every ending is one of the three outcomes the
 * host understands, because a thrown error would leave a job with no report.
 */
export async function replay(
  session: CdpSession,
  options: ReplayOptions,
): Promise<ReplayOutcome> {
  const start = replayStartIndex(options.steps);
  return (await runSteps(session, options, fresh(start), undefined)) as ReplayOutcome;
}

/**
 * R-13 first half: runs the steps (login phase skipped, as [`replay`]) up to
 * the first step whose `seq >= stopBeforeSeq` and stops WITHOUT running it.
 * Running out of steps first is `stop_before_seq_not_reached` — never a
 * success, or the host would believe a run with no submit had been held.
 */
export async function replayUntil(
  session: CdpSession,
  options: ReplayOptions,
  stopBeforeSeq: number,
): Promise<ReplayOutcome | ReplayPause> {
  const start = replayStartIndex(options.steps);
  return runSteps(session, options, fresh(start), stopBeforeSeq);
}

/**
 * R-13 second half: continues a paused replay from the step it stopped
 * before. Counts, `result` and `download` add up across both halves.
 */
export async function resumeReplay(
  session: CdpSession,
  options: ReplayOptions,
  held: ReplayPause,
): Promise<ReplayOutcome> {
  return (await runSteps(session, options, held, undefined)) as ReplayOutcome;
}

/** Where a run starts: nothing done yet, `start` steps (the sign-in) skipped. */
function fresh(start: number): ReplayPause {
  return { status: "paused", nextIndex: start, filled: [], steps_run: 0, steps_skipped: start };
}

/**
 * The one replay loop. Starts at `from.nextIndex` carrying `from`'s counts;
 * with `stopBeforeSeq` it returns a pause instead of running the stop step.
 */
async function runSteps(
  session: CdpSession,
  options: ReplayOptions,
  from: ReplayPause,
  stopBeforeSeq: number | undefined,
): Promise<ReplayOutcome | ReplayPause> {
  const cursor: { seq?: number } = {};
  const outcome = await runLoop(session, options, from, stopBeforeSeq, cursor);
  if (outcome.status === "failed" && cursor.seq !== undefined && outcome.failed_step_seq === undefined) {
    return { ...outcome, failed_step_seq: cursor.seq };
  }
  if (
    (outcome.status === "login_required" || outcome.status === "manual_input_required") &&
    cursor.seq !== undefined
  ) {
    return { ...outcome, at_seq: cursor.seq };
  }
  return outcome;
}

/** [`runSteps`]' body; `cursor.seq` is the step in hand while one is. */
async function runLoop(
  session: CdpSession,
  options: ReplayOptions,
  from: ReplayPause,
  stopBeforeSeq: number | undefined,
  cursor: { seq?: number },
): Promise<ReplayOutcome | ReplayPause> {
  const params = options.dynamicParams ?? {};
  const filled = [...from.filled];
  let download = from.download;
  let capture = from.capture;
  let result = from.result;
  let run = from.steps_run;
  // Page 0 is the tab the job runs in; a popup a `new_page` step opened is
  // `page_index` N. Every step acts on the page it was recorded on.
  const pages = new Map<number, Page>();
  const allowedOrigins = allowedPageOrigins(options.steps, params);
  const checkLogin = !isCaptureOnly(options.steps);

  /** Asks the person (`replay-pages.ts`); `null` = carry on, else the outcome that ends the run. */
  const needPerson = (step: Step, page: Page, reason: PersonRequest["reason"]) =>
    askPerson(options.waitForPerson, step, page, reason);

  const refused = firstUnreplayable(options.steps, from.nextIndex, REPLAYABLE_ACTIONS,
    options.testMode ? options.testStopBeforeSeq : undefined);
  if (refused) {
    cursor.seq = refused.seq;
    return { status: "failed", reason: `unsupported_action:${refused.action}` };
  }

  try {
    await session.send("Page.enable");
    await session.send("Runtime.enable");
    // Requests in flight decide "page quiet" before every interaction (actionable.ts).
    await session.send("Network.enable");
    pages.set(0, { session, activity: watchPageActivity(session) });
    for (const [index, popup] of from.popups ?? []) {
      // A resume after a pause: the popups the first half opened are still attached.
      pages.set(index, { session: popup, activity: watchPageActivity(popup) });
    }
    // No download-folder command is sent: neither `Browser.setDownloadBehavior`
    // nor `Page.setDownloadBehavior` is reachable from a tab-scoped
    // `chrome.debugger` session (measured on Chrome 148). The file lands in the
    // person's own download folder and the host verifies + moves it — AD-1, and
    // the reason `downloads.ts` reports a path instead of a name.

    for (let index = from.nextIndex; index < options.steps.length; index += 1) {
      const step = options.steps[index];
      if (options.testMode && isTestStop(step, options.testStopBeforeSeq)) {
        // R-6: a test replay proves the steps up to the submit, and stops.
        const stopped: ReplayOutcome = {
          status: "success",
          ...artifactOf(download, capture),
          steps_run: run,
          steps_skipped: from.steps_skipped,
          stopped_before_seq: step.seq,
        };
        return result ? { ...stopped, result } : stopped;
      }
      if (stopBeforeSeq !== undefined && step.seq >= stopBeforeSeq) {
        // R-13: the commit step is NOT run here — the person decides first.
        const pause: ReplayPause = {
          status: "paused",
          nextIndex: index,
          filled,
          steps_run: run,
          steps_skipped: from.steps_skipped,
          ...(pages.size > 1
            ? { popups: new Map([...pages].filter(([index]) => index !== 0).map(([index, page]) => [index, page.session] as const)) }
            : {}),
        };
        return { ...pause, ...(result ? { result } : {}), ...artifactOf(download, capture) };
      }
      options.onProgress?.({ seq: step.seq, action: step.action });
      cursor.seq = step.seq;

      if (!(REPLAYABLE_ACTIONS as readonly string[]).includes(step.action)) {
        return { status: "failed", reason: `unsupported_action:${step.action}` };
      }

      // Popups: opening and closing are about the page set, not about a page.
      if (step.action === "new_page") {
        const opened = await openPopup(pages, step, allowedOrigins);
        if (opened !== null) {
          return opened;
        }
        run += 1;
        continue;
      }
      if (step.action === "close_page") {
        const index = step.page_index ?? 0;
        const closing = pages.get(index);
        // Page 0 stays: it is the tab the job runs in. A popup the page already
        // closed itself is simply gone.
        if (closing && index !== 0) {
          closing.activity.stop();
          pages.delete(index);
          await closing.session.detach();
        }
        run += 1;
        continue;
      }
      const target = pages.get(step.page_index ?? 0);
      if (!target) {
        return { status: "failed", reason: `step_${step.seq}_page_missing` };
      }
      if (step.action === "wait_manual") {
        // A step only the person can do, recorded as such. Nothing is typed here.
        const waited = await needPerson(step, target, "manual");
        if (waited !== null) {
          return waited;
        }
        run += 1;
        continue;
      }

      // Before touching anything: is this still a signed-in session? Checked
      // per step rather than once, because a portal can expire mid-run.
      const login = checkLogin ? await detectLogin(target.session) : { required: false };
      if (login.required) {
        return { status: "login_required", system: login.system };
      }
      // A code field INSIDE the flow (the person is signed in): they type it on
      // the page, we wait. Only they have the code; it never passes through here.
      let waitedHere = false;
      if ("manualInput" in login && login.manualInput === true) {
        const waited = await needPerson(step, target, "otp");
        if (waited !== null) {
          return waited;
        }
        waitedHere = true;
      }
      // A recorded secret field with nothing to type (the recording kept no
      // password or code): if its field is on the page the person fills it in
      // (once), if not — a sign-in page this session already passed — skip it.
      if (step.action === "input" && step.sensitive === true && (step.value ?? "") === "") {
        if (!waitedHere && (await fieldPresent(target.session, step))) {
          const waited = await needPerson(step, target, "otp");
          if (waited !== null) {
            return waited;
          }
        }
        run += 1;
        continue;
      }
      // R-8: in the right account before this step runs — or stop, with nothing
      // downloaded after it.
      const checked = await runAccountChecks(target.session, step, options.checks ?? [], params);
      if (checked !== null) {
        return checked;
      }
      const session = target.session;
      const activity = target.activity;

      switch (step.action) {
        case "navigate": {
          if (!step.url) {
            return { status: "failed", reason: `step_${step.seq}_url_missing` };
          }
          const loaded = waitForEvent(session, "Page.loadEventFired", LOAD_TIMEOUT_MS);
          await session.send("Page.navigate", { url: step.url });
          try {
            await loaded;
          } catch {
            // A page that never fires `load` (long-polling app shells) is not a
            // failure on its own; the next step's selector wait decides.
          }
          break;
        }
        case "wait": {
          await sleep(stepTimeoutMs(step));
          break;
        }
        case "download":
        case "capture_page": {
          const saved = await saveArtifact(session, step, options.downloads, options.captureChunks, DOWNLOAD_TIMEOUT_MS);
          if ("refused" in saved) {
            return { status: "failed", reason: saved.refused };
          }
          // One artifact per job, the last one wins (as before) — never both.
          ({ download, capture } = saved);
          break;
        }
        case "read_text": {
          const read = await readText(session, step);
          if (typeof read !== "string") {
            return read;
          }
          // `parseSteps` guarantees `result_field` on a read_text step.
          result = { ...result, [step.result_field as string]: read };
          break;
        }
        default: {
          const acted = await act(session, step, params, activity);
          if (acted !== null) {
            return acted;
          }
          if (step.action === "input" || step.action === "select") {
            // Resolved without error a moment ago in `act`. A sensitive value
            // never leaves the extension, not even for the person's summary.
            filled.push({
              seq: step.seq,
              value: step.sensitive === true ? null : resolveValue(step.value, params),
            });
          }
        }
      }
      run += 1;
    }
  } catch (error) {
    return { status: "failed", reason: describe(error) };
  } finally {
    for (const page of pages.values()) {
      page.activity.stop();
    }
  }
  cursor.seq = undefined;

  if (stopBeforeSeq !== undefined) {
    return { status: "failed", reason: "stop_before_seq_not_reached" };
  }
  const done: ReplayOutcome = {
    status: "success",
    ...artifactOf(download, capture),
    steps_run: run,
    steps_skipped: from.steps_skipped,
  };
  return result ? { ...done, result } : done;
}

/** The artifact members actually held: none, `download` or `capture` — no `undefined` keys. */
function artifactOf(download?: CompletedDownload, capture?: CaptureDescriptor) {
  return { ...(download ? { download } : {}), ...(capture ? { capture } : {}) };
}

/** Test mode stops before the server's commit point, when there is one. */
function isTestStop(step: Step, stopBeforeSeq: number | undefined): boolean {
  return stopBeforeSeq !== undefined && step.seq >= stopBeforeSeq;
}
