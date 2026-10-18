/**
 * MV3 service worker — the extension's only long-lived piece.
 *
 * It does one thing: serve the four instructions the host can send, in the tab
 * the person is looking at, and answer with exactly one `*.done` frame.
 *
 * ```text
 *   host --replay.start--> [attach CDP, replay steps] --replay.done--> host
 *   host --record.start--> [attach CDP, install listener] --record.done(ack)--> host
 *   host --record.stop---> [stop, collect steps] --record.done(steps)--> host
 *   host --replay.cancel-> [detach] --replay.done(cancelled)--> host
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
import { activeTabId, attachTab, type CdpSession } from "./cdp";
import { chromeDownloadWatcher } from "./downloads";
import {
  EnvelopeError,
  NATIVE_HOST_NAME,
  extensionMessage,
  parseHostMessage,
  type HostMessage,
} from "./native";
import { type Recorder, startRecording } from "./record";
import { describe, replay } from "./replay";
import { parseSteps, type Step } from "./steps";

let port: chrome.runtime.Port | undefined;

/** The job in flight. One at a time: two replays in one tab would interleave. */
type Live =
  | { kind: "replay"; session: CdpSession }
  | { kind: "record"; session: CdpSession; recorder: Recorder };

let live: Live | undefined;

function send(type: "replay.done" | "record.done" | "replay.event" | "record.event", id: string, body: Record<string, unknown>): void {
  port?.postMessage(extensionMessage(type, id, body));
}

/** Ends the attached session, whatever happened. */
async function release(): Promise<void> {
  const current = live;
  live = undefined;
  if (current) {
    await current.session.detach();
  }
}

/** Handles one validated host frame, answering exactly once. */
export async function handleHostMessage(message: HostMessage): Promise<void> {
  const id = String(message.id);
  switch (message.type) {
    case "replay.start":
      await onReplayStart(message, id);
      return;
    case "replay.cancel":
      await release();
      send("replay.done", id, { status: "failed", reason: "cancelled" });
      return;
    case "record.start":
      await onRecordStart(message, id);
      return;
    case "record.stop":
      await onRecordStop(id);
      return;
    default: {
      // Unreachable: parseHostMessage rejected unknown types. Kept so a new
      // type added to the union fails the type check here too.
      const unexpected: never = message.type;
      throw new EnvelopeError("unknown_type", String(unexpected));
    }
  }
}

async function onReplayStart(message: HostMessage, id: string): Promise<void> {
  if (live) {
    send("replay.done", id, { status: "failed", reason: "busy" });
    return;
  }
  let steps: Step[];
  try {
    steps = parseSteps(message.steps);
  } catch (error) {
    send("replay.done", id, { status: "failed", reason: describe(error) });
    return;
  }
  // No `download_dir` is read: the host stopped sending one (AD-1 — an
  // extension cannot point Chrome at a folder), and it is the host that
  // verifies the downloaded file and moves it into the granted folder.
  const dynamicParams = readParams(message.dynamic_params);

  let session: CdpSession;
  try {
    session = await attachTab(await activeTabId());
  } catch (error) {
    send("replay.done", id, { status: "failed", reason: describe(error) });
    return;
  }
  live = { kind: "replay", session };

  // The watcher is created BEFORE the steps run: a fast download must not
  // complete before anything is listening for it.
  const downloads = chromeDownloadWatcher();
  const outcome = await replay(session, {
    steps,
    dynamicParams,
    downloads,
    onProgress: (progress) => send("replay.event", id, progress),
  });
  await release();
  send("replay.done", id, { ...outcome });
}

async function onRecordStart(message: HostMessage, id: string): Promise<void> {
  if (live) {
    send("record.done", id, { status: "failed", reason: "busy" });
    return;
  }
  const startUrl = typeof message.start_url === "string" ? message.start_url : undefined;
  try {
    const session = await attachTab(await activeTabId());
    const recorder = await startRecording(session, {
      startUrl,
      onStep: (step) => send("record.event", id, { seq: step.seq, action: step.action }),
    });
    live = { kind: "record", session, recorder };
    // An ack, not a result: the steps arrive with `record.stop`. The host reads
    // `status` here to tell the person that recording has begun.
    send("record.done", id, { status: "started" });
  } catch (error) {
    await release();
    send("record.done", id, { status: "failed", reason: describe(error) });
  }
}

async function onRecordStop(id: string): Promise<void> {
  const current = live;
  if (!current || current.kind !== "record") {
    send("record.done", id, { status: "failed", reason: "not_recording" });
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
    send("record.done", id, { status: "success", steps });
  } catch (error) {
    await release();
    send("record.done", id, { status: "failed", reason: describe(error) });
  }
}

/** `dynamic_params` as a string map; anything else is ignored, not guessed. */
export function readParams(raw: unknown): Record<string, string> {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === "string") {
      out[key] = value;
    }
  }
  return out;
}

/** Connects to the host. Idempotent: an existing port is reused. */
export function connectHost(): chrome.runtime.Port {
  if (port) {
    return port;
  }
  const opened = chrome.runtime.connectNative(NATIVE_HOST_NAME);
  opened.onMessage.addListener((raw: unknown) => {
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
      const kind = message.type.startsWith("record") ? "record.done" : "replay.done";
      send(kind, String(message.id), { status: "failed", reason: describe(error) });
    });
  });
  opened.onDisconnect.addListener(() => {
    // The host owns reconnect timing (it holds the lease); the extension just
    // forgets the port so the next job opens a fresh one, and drops any job in
    // flight — nobody is listening for its report any more.
    port = undefined;
    void release();
  });
  port = opened;
  return opened;
}

// `chrome` is absent in the vitest environment, where this module is imported
// for its pure functions only.
if (typeof chrome !== "undefined" && chrome.runtime?.onStartup) {
  chrome.runtime.onStartup.addListener(() => {
    connectHost();
  });
  chrome.runtime.onInstalled.addListener(() => {
    connectHost();
  });
}
