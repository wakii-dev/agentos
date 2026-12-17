/**
 * MV3 service worker — the extension's only long-lived piece.
 *
 * It does one thing: serve the five instructions the host can send, in the tab
 * the person is looking at, and answer with exactly one `*.done` frame each.
 *
 * ```text
 *   host --replay.start--> [attach CDP, replay steps] --replay.done--> host
 *     + stop_before_seq    [... stop BEFORE that step, keep CDP] --replay.done(paused, filled)--> host
 *   host --replay.resume-> [run the held steps from the stop step, detach] --replay.done--> host
 *   host --record.start--> [attach CDP, install listener] --record.done(ack)--> host
 *   host --record.stop---> [stop, collect steps] --record.done(steps, effect)--> host
 *   host --replay.cancel-> [detach, paused or not] --replay.done(cancelled)--> host
 * ```
 *
 * Rules from the SDD this file keeps:
 *
 * * **The host dials the work; the extension never dials out.** No `fetch`, no
 *   token, no presigned URL in here (§4.4 "Giới hạn & luật"). Results go back
 *   through the native port and nowhere else.
 * * **Nothing is persisted.** A service worker is restarted at will, so the
 *   only state is the job in flight, held in memory; a restart ends it with a
 *   report rather than leaving the host waiting.
 * * **One answer per instruction.** Every path answers, including the failures
 *   — an unanswered frame is a job that hangs until the host's timeout.
 */
import {
  BLANK_URL,
  attachTab,
  type CdpSession,
  forgetDetachedTab,
  openRecordingTab,
  tabExists,
} from "./cdp";
import {
  EnvelopeError,
  type ExtensionMessageType,
  extensionMessage,
  parseHostMessage,
  type HostMessage,
} from "./native";
import { runProbe } from "./probe";
import { classifyRecording, startRecording, withLoginPhaseMarker } from "./record";
import { describe } from "./replay";
import {
  PAUSED_JOB_MISMATCH,
  type ReplayJobHost,
  cancelAttaching,
  cancelNamesAnotherJob,
  cancelPersonWait,
  continueReplayJob,
  resumeReplayJob,
  startReplay,
} from "./replay-job";
import type { Step } from "./steps";
import { createHostPort } from "./host-port";
import { createPopupHost } from "./popup-host";
import { readStartUrl } from "./host-input";
import {
  type Live, MAX_RECOVERIES, REATTACH_DELAYS_MS, TAB_POLL_MS, TAB_SETTLE_MS,
  currentTabId, detachPopups, recordFailure, replacedBy,
} from "./sw-live";

export { RECONNECT_MAX_MS, RECONNECT_MIN_MS } from "./host-port";
export { readParams, readStartUrl } from "./host-input";
export { MAX_RECOVERIES, REATTACH_DELAYS_MS, TAB_SETTLE_MS } from "./sw-live";

let live: Live | undefined;

/**
 * How the last session ended without being asked to, and the steps it had
 * captured — reported on the next `record.stop` (R-5: the steps are kept).
 */
let lost: { reason: string; steps: Step[] } | undefined;

/** A re-attach in progress; `record.stop` waits for it instead of racing it. */
let recovering: Promise<void> | undefined;

/** Set by `record.stop`: a recovery in progress stops waiting and ends now. */
let stopRequested = false;
let wake: (() => void) | undefined;

/** Sleeps, but returns at once when `record.stop` asks the recovery to end. */
function pause(ms: number): Promise<void> {
  if (stopRequested || ms <= 0) {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    const timer = setTimeout(done, ms);
    function done() {
      clearTimeout(timer);
      if (wake === done) {
        wake = undefined;
      }
      resolve();
    }
    wake = done;
  });
}

/**
 * Chrome detached the debugger by itself (`chrome.debugger.onDetach`).
 *
 * * `canceled_by_user` — the person pressed "Cancel" on the debugging bar: the
 *   recording ends, the steps so far are kept, the reason is reported.
 * * `target_closed` with the tab still there (or replaced by a new id): wait
 *   for it to load and re-attach with bounded retries ([`REATTACH_DELAYS_MS`]),
 *   keep recording, numbering on. Every cut is recovered, up to
 *   [`MAX_RECOVERIES`] per recording.
 * * `target_closed` with the tab gone: the recording ends as `tab_closed`.
 * * Budget spent with the tab still there: ends as `reattach_failed`, steps
 *   kept.
 *
 * Without this the job stayed "live" for ever and every later start was
 * refused as `busy` while the window showed nothing.
 */
export function onSessionLost(tabId: number, reason: string): Promise<void> {
  forgetDetachedTab(tabId);
  const current = live;
  if (current?.kind === "record") {
    const popup = current.popups?.get(tabId);
    if (popup) {
      // A popup closed (or was cut): the recording goes on in the first tab.
      current.popups?.delete(tabId);
      current.recorder.closePage(popup.page);
      return Promise.resolve();
    }
  }
  if (!current || current.session.tabId !== tabId) {
    return Promise.resolve();
  }
  live = undefined;
  if (current.kind === "replay" || current.kind === "replay_paused") {
    if (current.kind === "replay_paused") {
      clearTimeout(current.timer);
    }
    lost = { reason: `replay_detached:${reason}`, steps: [] };
    void current.session.detach();
    return Promise.resolve();
  }
  const kept = current.recorder.steps();
  detachPopups(current);
  if (reason !== "target_closed") {
    end(current, reason === "canceled_by_user" ? "canceled_by_user" : `record_detached:${reason}`, kept);
    return Promise.resolve();
  }
  const attempt: Promise<void> = reattach(current, kept).finally(() => {
    if (recovering === attempt) {
      recovering = undefined;
    }
  });
  recovering = attempt;
  return attempt;
}

/**
 * `chrome.tabs.onReplaced`: the recorded tab now has a new id. Followed, and if
 * the session on the old id is still held, recovered onto the new one.
 */
export function onTabReplaced(addedTabId: number, removedTabId: number): Promise<void> {
  replacedBy.set(removedTabId, addedTabId);
  if (live?.kind === "record" && live.session.tabId === removedTabId) {
    return onSessionLost(removedTabId, "target_closed");
  }
  return Promise.resolve();
}

/**
 * `chrome.tabs.onCreated`: a tab the recorded page (or one of its popups)
 * opened is attached and recorded too — a bank's "statement" window is where
 * the OTP and the download are. A tab opened by anything else is left alone.
 */
export async function onTabCreated(tab: { id?: number; openerTabId?: number }): Promise<void> {
  const current = live;
  if (current?.kind !== "record" || typeof tab.id !== "number" || typeof tab.openerTabId !== "number") {
    return;
  }
  if (tab.openerTabId !== current.session.tabId && !current.popups?.has(tab.openerTabId)) {
    return;
  }
  let popup: CdpSession | undefined;
  try {
    popup = await attachTab(tab.id);
    const page = await current.recorder.addPage(popup);
    if (live !== current) {
      // The recording ended while the popup was being attached.
      await popup.detach();
      return;
    }
    current.popups ??= new Map();
    current.popups.set(tab.id, { session: popup, page });
  } catch (error) {
    console.warn(`[cowork] could not record popup tab ${tab.id}`, error);
    await popup?.detach();
  }
}

/** Ends a recording Chrome cut, keeping what it captured. */
function end(current: Live, reason: string, kept: Step[]): void {
  lost = { reason, steps: kept };
  // Drops the dead session's listeners; Chrome has already detached the tab.
  void current.session.detach();
}

/** Waits (bounded) for the tab to finish loading. `false` when it is gone. */
async function tabSettled(tabId: number, budgetMs: number): Promise<boolean> {
  const deadline = Date.now() + budgetMs;
  for (;;) {
    let status: string | undefined;
    try {
      status = (await chrome.tabs.get(tabId)).status;
    } catch {
      return false;
    }
    if (status !== "loading" || Date.now() >= deadline || stopRequested) {
      return true;
    }
    await pause(TAB_POLL_MS);
  }
}

async function reattach(current: Extract<Live, { kind: "record" }>, kept: Step[]): Promise<void> {
  const original = current.session.tabId;
  // Released first: the old adapter would otherwise detach the new session.
  await current.session.detach();
  const recoveries = (current.recoveries ?? 0) + 1;
  if (recoveries > MAX_RECOVERIES) {
    lost = { reason: "reattach_failed", steps: kept };
    return;
  }
  let lastError: unknown;
  for (const delay of REATTACH_DELAYS_MS) {
    await pause(delay);
    if (stopRequested) {
      break;
    }
    let tabId = currentTabId(original);
    if (!(await tabExists(tabId))) {
      // A replacement announces itself just after the old id disappears.
      await pause(TAB_POLL_MS * 2);
      tabId = currentTabId(original);
      if (!(await tabExists(tabId))) {
        lost = { reason: "tab_closed", steps: kept };
        return;
      }
    }
    if (!(await tabSettled(tabId, TAB_SETTLE_MS))) {
      continue;
    }
    let session: CdpSession | undefined;
    try {
      session = await attachTab(tabId);
      const recorder = await startRecording(session, { resumeFrom: kept, onStep: current.onStep });
      live = { kind: "record", session, recorder, onStep: current.onStep, recoveries };
      lost = undefined;
      return;
    } catch (error) {
      lastError = error;
      await session?.detach();
    }
  }
  const tabId = currentTabId(original);
  if (!(await tabExists(tabId))) {
    lost = { reason: "tab_closed", steps: kept };
    return;
  }
  if (lastError !== undefined) {
    // A diagnostic for the person's own machine; the host only gets the code.
    console.warn(`[cowork] re-attach to tab ${tabId} gave up`, lastError);
  }
  lost = { reason: "reattach_failed", steps: kept };
}

/** For tests: the job currently held. */
export function liveKind(): Live["kind"] | undefined {
  return live?.kind;
}

/** For tests: install a held job without a browser. */
export function holdForTest(next: Live | undefined): void {
  live = next;
  lost = undefined;
}

/** For tests: forget the port, the job and any pending reconnect. */
export function resetForTest(): void {
  host.reset();
  live = undefined;
  lost = undefined;
  recovering = undefined;
  replacedBy.clear();
  stopRequested = false;
  wake = undefined;
}

function send(type: ExtensionMessageType, id: string, body: Record<string, unknown>): void {
  host.post(extensionMessage(type, id, body));
}

/** Ends the attached session, whatever happened. */
async function release(): Promise<void> {
  const current = live;
  live = undefined;
  // A replay waiting on the person ends with `cancelled`, not on a dead session.
  cancelPersonWait();
  if (current?.kind === "replay_paused") {
    clearTimeout(current.timer);
  }
  detachPopups(current);
  if (current) {
    await current.session.detach();
  }
}

/** The `live` slot, `release` and `send`, lent to the replay instructions. */
const replayJobHost: ReplayJobHost = {
  current: () => live,
  hold: (next) => {
    live = next;
  },
  release,
  send,
};

/** Handles one validated host frame, answering exactly once. */
export async function handleHostMessage(message: HostMessage): Promise<void> {
  const id = String(message.id);
  switch (message.type) {
    case "replay.start":
      await startReplay(replayJobHost, message, id);
      return;
    case "replay.cancel":
      // Also ends a paused session (R-13): the debugger is detached — but only
      // for the job that paused it; another job's cancel leaves it alone.
      if (cancelNamesAnotherJob(live, message)) {
        send("replay.done", id, { status: "failed", reason: PAUSED_JOB_MISMATCH });
        return;
      }
      cancelAttaching(message);
      await release();
      send("replay.done", id, { status: "failed", reason: "cancelled" });
      return;
    case "replay.resume":
      await resumeReplayJob(replayJobHost, message, id);
      return;
    case "replay.continue":
      await continueReplayJob(replayJobHost, message, id);
      return;
    case "record.start":
      await onRecordStart(message, id);
      return;
    case "record.stop":
      await onRecordStop(id);
      return;
    case "probe.start":
      send("probe.done", id, await runProbe(message));
      return;
    default: {
      // Unreachable (parseHostMessage rejects unknown types); a new type fails tsc here.
      const unexpected: never = message.type;
      throw new EnvelopeError("unknown_type", String(unexpected));
    }
  }
}

/**
 * `record.start {new_tab: true, start_url?}` — always records in a NEW tab
 * (R-1), opened at `start_url` or blank for the person to type into (R-2).
 * `new_tab` is not read: there is no "record in the current tab" mode left,
 * because that mode was the wrong-tab bug (G-1).
 */
async function onRecordStart(message: HostMessage, id: string): Promise<void> {
  if (live || recovering) {
    send("record.done", id, { status: "failed", reason: "busy" });
    return;
  }
  const startUrl = readStartUrl(message.start_url);
  if (startUrl === null) {
    send("record.done", id, { status: "failed", reason: "invalid_start_url" });
    return;
  }
  const url = startUrl ?? BLANK_URL;
  const onStep = (step: Step) => send("record.event", id, { seq: step.seq, action: step.action });
  let session: CdpSession | undefined;
  try {
    const tabId = await openRecordingTab(url);
    // That tab by id — never "the active tab" (of whichever window was last used).
    session = await attachTab(tabId);
    const recorder = await startRecording(session, { startUrl, openedAtStartUrl: true, onStep });
    live = { kind: "record", session, recorder, onStep };
    lost = undefined;
    replacedBy.clear();
    // An ack, not a result: the steps arrive with `record.stop`.
    send("record.done", id, { status: "started", tab_id: tabId, url });
  } catch (error) {
    await session?.detach();
    send("record.done", id, { status: "failed", reason: recordFailure(error) });
  }
}

async function onRecordStop(id: string): Promise<void> {
  if (recovering) {
    // The person stopped while Chrome had the session cut: no point waiting
    // out the re-attach budget — end it now with what was kept.
    stopRequested = true;
    wake?.();
    try {
      await recovering;
    } finally {
      stopRequested = false;
    }
  }
  const current = live;
  if (!current || current.kind !== "record") {
    const ended = lost;
    lost = undefined;
    if (ended && ended.steps.length > 0) {
      // Chrome cut the session, but what was recorded before is real work:
      // returned with the reason as a notice rather than thrown away (R-5).
      const steps = withLoginPhaseMarker(ended.steps);
      send("record.done", id, { status: "success", steps, effect: classifyRecording(steps), notice: ended.reason });
      return;
    }
    send("record.done", id, { status: "failed", reason: ended?.reason ?? "not_recording" });
    return;
  }
  try {
    const steps = await current.recorder.stop();
    await release();
    if (steps.length === 0) {
      // An empty recording is a failure, not an empty success: saving it would
      // create a skill that does nothing.
      send("record.done", id, { status: "failed", reason: "no_steps" });
      return;
    }
    send("record.done", id, { status: "success", steps, effect: classifyRecording(steps) });
  } catch (error) {
    await release();
    send("record.done", id, { status: "failed", reason: describe(error) });
  }
}

/** The bridge to the host: frames in, frames out, re-dialled on its own. */
const host = createHostPort({
  onMessage(raw: unknown): void {
    let message: HostMessage;
    try {
      message = parseHostMessage(raw);
    } catch (error) {
      if (error instanceof EnvelopeError) {
        console.warn(`[cowork] rejected host frame — ${error.message}`);
        return;
      }
      throw error;
    }
    void handleHostMessage(message).catch((error: unknown) => {
      // A handler that throws would leave the host waiting; report instead.
      const kind = `${message.type.split(".")[0]}.done` as ExtensionMessageType;
      send(kind, String(message.id), { status: "failed", reason: describe(error) });
    });
  },
  onDisconnect(): void {
    // Nobody is listening for the job's report any more.
    void release();
  },
});

/** Connects to the host. Idempotent: an existing port is reused. */
export function connectHost(): chrome.runtime.Port | undefined {
  return host.connect();
}

export const popup = createPopupHost({ bridge: () => host.status(), job: () => live, stop: (tabId) => onSessionLost(tabId, "canceled_by_user") });

// `chrome` is absent in the vitest environment, where this module is imported
// for its pure functions only.
if (typeof chrome !== "undefined" && chrome.runtime?.onStartup) {
  for (const started of [chrome.runtime.onStartup, chrome.runtime.onInstalled]) {
    started.addListener(() => void connectHost());
  }
  chrome.debugger.onDetach.addListener((source, reason) => {
    if (typeof source.tabId === "number") {
      void onSessionLost(source.tabId, String(reason));
    }
  });
  chrome.tabs.onReplaced.addListener((addedTabId, removedTabId) => {
    void onTabReplaced(addedTabId, removedTabId);
  });
  popup.listen();
  chrome.tabs.onCreated.addListener((tab) => {
    void onTabCreated(tab);
  });
  // An idle worker is stopped with its reconnect timer; dial on every start
  // (idempotent: an open port is reused).
  connectHost();
}
