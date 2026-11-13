/**
 * A form submit pauses before the commit step and waits for the host (spec
 * mcp-enablement R-13): `replay.start {stop_before_seq}` → `paused`, then
 * `replay.resume` / `replay.cancel` / the bound.
 *
 * Driven through `handleHostMessage` against the shared fake `chrome`, so the
 * real `chrome.debugger` adapter runs and "was the submit clicked", "was the
 * tab detached" are observed at the API call.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetDetachedTab } from "../src/cdp";
import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { PAUSED_SESSION_MAX_MS } from "../src/replay-job";
import { connectHost, handleHostMessage, liveKind, onSessionLost, resetForTest } from "../src/sw";
import { page } from "./fake-cdp";
import { type FakeChrome, installFakeChrome, removeFakeChrome } from "./fake-chrome";

/** Where the submit button sits — no other element is at this point. */
const SUBMIT = { x: 500, y: 600 };

const css = (value: string) => [{ strategy: "css", value }];

/** read → type → type (sensitive) → select → SUBMIT (seq 4) → read. */
const STEPS = [
  { seq: 0, action: "read_text", result_field: "so_hd", selectors: css("#so_hd") },
  { seq: 1, action: "input", value: "${ky}", dynamic: true, selectors: css("#ky") },
  { seq: 2, action: "input", value: "${pin}", sensitive: true, selectors: css("#pin") },
  { seq: 3, action: "select", value: "Q3", selectors: css("#quy") },
  { seq: 4, action: "click", selectors: css("#gui") },
  { seq: 5, action: "read_text", result_field: "ma_tra_cuu", selectors: css("#ma") },
];
const PARAMS = { ky: "10/2026", pin: "246810" };

let chrome: FakeChrome;
let frame = 0;

beforeEach(() => {
  resetForTest();
  chrome = installFakeChrome();
  const answer = page({ text: "OK" });
  chrome.evaluate = (expression, field) =>
    expression.includes("getBoundingClientRect") && expression.includes('"#gui"')
      ? SUBMIT
      : answer(expression, field);
  connectHost();
});

afterEach(() => {
  resetForTest();
  forgetDetachedTab(chrome.activeTab);
  vi.useRealTimers();
  removeFakeChrome();
});

async function host(type: string, body: Record<string, unknown> = {}): Promise<string> {
  const id = `nm_${++frame}`;
  await handleHostMessage(parseHostMessage({ ...body, v: ENVELOPE_VERSION, id, type }));
  return id;
}

/** The one `replay.done` answered on `id`. */
function answer(id: string): Record<string, unknown> {
  const done = chrome.posted.filter((f) => f.id === id && f.type === "replay.done");
  expect(done).toHaveLength(1);
  const { v: _v, id: _id, type: _type, ...body } = done[0];
  return body;
}

function submitClicks(): unknown[] {
  return chrome.commands.filter(
    (c) => c.method === "Input.dispatchMouseEvent" && (c.params as { x?: number }).x === SUBMIT.x,
  );
}

const JOB = "ej_00000000000000a1";
const pauseAtSubmit = (jobId: string = JOB) =>
  host("replay.start", { job_id: jobId, steps: STEPS, dynamic_params: PARAMS, stop_before_seq: 4 });

describe("replay.start with stop_before_seq", () => {
  it("stops BEFORE the commit step, reports what was filled, keeps the tab attached", async () => {
    const id = await pauseAtSubmit();
    expect(answer(id)).toEqual({
      status: "paused",
      filled: [
        { seq: 1, value: "10/2026" },
        { seq: 2, value: null },
        { seq: 3, value: "Q3" },
      ],
      steps_run: 4,
      steps_skipped: 0,
    });
    // RED when the stop check goes: the submit would be pressed before anyone decided.
    expect(submitClicks()).toEqual([]);
    expect(chrome.posted.some((f) => f.type === "replay.event" && f.seq === 4)).toBe(false);
    expect(chrome.detachedTabs).toEqual([]);
    expect(liveKind()).toBe("replay_paused");
    // The sensitive value never leaves the extension.
    expect(JSON.stringify(chrome.posted)).not.toContain("246810");
  });

  it("answers busy to any start while paused", async () => {
    await pauseAtSubmit();
    expect(answer(await host("replay.start", { steps: STEPS }))).toEqual({ status: "failed", reason: "busy" });
    const record = await host("record.start", { new_tab: true });
    expect(chrome.posted.find((f) => f.id === record)).toMatchObject({ status: "failed", reason: "busy" });
    expect(liveKind()).toBe("replay_paused");
  });

  it("fails a run that never reaches the stop — never a plain success", async () => {
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, dynamic_params: PARAMS, stop_before_seq: 9 });
    expect(answer(id)).toEqual({ status: "failed", reason: "stop_before_seq_not_reached" });
    expect(chrome.detachedTabs).toEqual([chrome.activeTab]);
    expect(liveKind()).toBeUndefined();
  });

  it.each([-1, 1.5, "4", null, true])("refuses stop_before_seq %j without attaching", async (bad) => {
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, stop_before_seq: bad });
    expect(answer(id)).toEqual({ status: "failed", reason: "invalid_stop_before_seq" });
    expect(chrome.attachedTabs).toEqual([]);
  });

  it("without stop_before_seq runs straight through, as before", async () => {
    const id = await host("replay.start", { steps: STEPS, dynamic_params: PARAMS });
    expect(answer(id)).toEqual({
      status: "success",
      steps_run: 6,
      steps_skipped: 0,
      result: { so_hd: "OK", ma_tra_cuu: "OK" },
    });
    expect(submitClicks()).toHaveLength(2);
  });
});

describe("replay.resume", () => {
  it("runs the submit and the rest, then detaches; counts and result add up", async () => {
    await pauseAtSubmit();
    const id = await host("replay.resume", { job_id: JOB });
    // RED when the resume handler goes: the frame is answered `not_paused`.
    expect(answer(id)).toEqual({
      status: "success",
      steps_run: 6,
      steps_skipped: 0,
      result: { so_hd: "OK", ma_tra_cuu: "OK" },
    });
    expect(submitClicks().map((c) => (c as { params: { type: string } }).params.type)).toEqual([
      "mousePressed",
      "mouseReleased",
    ]);
    expect(chrome.posted.filter((f) => f.id === id && f.type === "replay.event").map((f) => f.seq)).toEqual([4, 5]);
    expect(chrome.detachedTabs).toEqual([chrome.activeTab]);
    expect(liveKind()).toBeUndefined();
    // Nothing held any more.
    expect(answer(await host("replay.resume", { job_id: JOB }))).toEqual({ status: "failed", reason: "not_paused" });
  });

  // Review R-13 #3. RED when `resumeReplayJob` stops comparing job ids: another
  // job's approval would press THIS job's submit.
  it.each([{ job_id: "ej_00000000000000b2" }, {}])(
    "never resumes a session paused by another job (%j)",
    async (body) => {
      await pauseAtSubmit();
      expect(answer(await host("replay.resume", body))).toEqual({
        status: "failed",
        reason: "paused_job_mismatch",
      });
      expect(submitClicks()).toEqual([]);
      expect(liveKind()).toBe("replay_paused");
      expect(chrome.detachedTabs).toEqual([]);
    },
  );

  it("refuses a stop it could not bind to a job, before attaching", async () => {
    const id = await host("replay.start", { steps: STEPS, dynamic_params: PARAMS, stop_before_seq: 4 });
    expect(answer(id)).toEqual({ status: "failed", reason: "invalid_job_id" });
    expect(chrome.attachedTabs).toEqual([]);
  });

  it("answers not_paused when nothing is held", async () => {
    expect(answer(await host("replay.resume"))).toEqual({ status: "failed", reason: "not_paused" });
  });
});

describe("ending a paused session without resuming", () => {
  it("another job's replay.cancel leaves the paused session alone", async () => {
    await pauseAtSubmit();
    expect(answer(await host("replay.cancel", { job_id: "ej_00000000000000b2" }))).toEqual({
      status: "failed",
      reason: "paused_job_mismatch",
    });
    expect(liveKind()).toBe("replay_paused");
    expect(chrome.detachedTabs).toEqual([]);
    // Review Pass 2: a cancel naming no job is not this job's cancel either.
    expect(answer(await host("replay.cancel"))).toEqual({ status: "failed", reason: "paused_job_mismatch" });
    expect(liveKind()).toBe("replay_paused");
  });

  it("replay.cancel detaches it, answers cancelled, and a later resume is not_paused", async () => {
    await pauseAtSubmit();
    expect(liveKind()).toBe("replay_paused");
    expect(answer(await host("replay.cancel", { job_id: JOB }))).toEqual({ status: "failed", reason: "cancelled" });
    expect(chrome.detachedTabs).toEqual([chrome.activeTab]);
    expect(answer(await host("replay.resume"))).toEqual({ status: "failed", reason: "not_paused" });
    expect(submitClicks()).toEqual([]);
  });

  it("Chrome cutting the session clears it like a replay", async () => {
    await pauseAtSubmit();
    expect(liveKind()).toBe("replay_paused");
    await onSessionLost(chrome.activeTab, "canceled_by_user");
    expect(liveKind()).toBeUndefined();
    expect(answer(await host("replay.resume"))).toEqual({ status: "failed", reason: "not_paused" });
  });

  it("is detached when the bound elapses, never resumed late", async () => {
    vi.useFakeTimers();
    await pauseAtSubmit();
    await vi.advanceTimersByTimeAsync(PAUSED_SESSION_MAX_MS - 1);
    expect(liveKind()).toBe("replay_paused");
    expect(chrome.detachedTabs).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(liveKind()).toBeUndefined();
    expect(chrome.detachedTabs).toEqual([chrome.activeTab]);
    expect(answer(await host("replay.resume"))).toEqual({ status: "failed", reason: "not_paused" });
    expect(submitClicks()).toEqual([]);
  });

  it("the bound is the host's 15-minute decision window", () => {
    expect(PAUSED_SESSION_MAX_MS).toBe(15 * 60 * 1000);
  });
});
