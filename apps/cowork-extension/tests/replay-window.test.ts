/**
 * `replay.start {tab: "dedicated"}` (spec cowork-sheet-row-enrich R-6): the job
 * runs in a window the extension opens for it — never the tab the person is
 * using — and that window is closed however the job ends.
 *
 * Driven through `handleHostMessage` against the shared fake `chrome`, so the
 * real `chrome.debugger` adapter runs and "which tab was attached", "was the
 * window closed" are observed at the API call.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetDetachedTab } from "../src/cdp";
import { DEDICATED_TAB, readTab } from "../src/host-input";
import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { PAUSED_SESSION_MAX_MS } from "../src/replay-job";
import { connectHost, handleHostMessage, liveKind, onSessionLost, resetForTest } from "../src/sw";
import { page } from "./fake-cdp";
import { type FakeChrome, installFakeChrome, removeFakeChrome } from "./fake-chrome";

const css = (value: string) => [{ strategy: "css", value }];

/** Two reads: nothing navigates, so a run settles at once. */
const STEPS = [
  { seq: 0, action: "read_text", result_field: "a", selectors: css("#a") },
  { seq: 1, action: "read_text", result_field: "b", selectors: css("#b") },
];
const JOB = "ej_00000000000000c1";

let chrome: FakeChrome;
let frame = 0;

beforeEach(() => {
  resetForTest();
  chrome = installFakeChrome();
  chrome.evaluate = page({ text: "OK" });
  connectHost();
});

afterEach(() => {
  resetForTest();
  forgetDetachedTab(chrome.activeTab);
  for (const created of chrome.windowsCreated) {
    forgetDetachedTab(created.tabId);
  }
  vi.useRealTimers();
  removeFakeChrome();
});

async function host(type: string, body: Record<string, unknown> = {}): Promise<string> {
  const id = `nm_w${++frame}`;
  await handleHostMessage(parseHostMessage({ ...body, v: ENVELOPE_VERSION, id, type }));
  return id;
}

function answer(id: string): Record<string, unknown> {
  const done = chrome.posted.filter((f) => f.id === id && f.type === "replay.done");
  expect(done).toHaveLength(1);
  const { v: _v, id: _id, type: _type, ...body } = done[0];
  return body;
}

/** The one window the job opened. */
function jobWindow() {
  expect(chrome.windowsCreated).toHaveLength(1);
  return chrome.windowsCreated[0];
}

/** Nothing was ever sent to, attached to or detached from the person's tab. */
function activeTabUntouched(): void {
  expect(chrome.attachedTabs).not.toContain(chrome.activeTab);
  expect(chrome.detachedTabs).not.toContain(chrome.activeTab);
  expect(chrome.commands.filter((c) => c.tabId === chrome.activeTab)).toEqual([]);
}

describe("replay.start with tab: dedicated", () => {
  it("runs in a new minimized window and closes it when the job succeeds", async () => {
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB });
    expect(answer(id)).toMatchObject({ status: "success", steps_run: 2 });
    const window = jobWindow();
    // RED when the window is opened focused / not minimized / as a popup / at a page URL (R-17).
    expect(window.props).toEqual({ url: "about:blank", state: "minimized", type: "normal" });
    expect(chrome.windowsUpdated).toEqual([]);
    expect(chrome.attachedTabs).toEqual([window.tabId]);
    expect(chrome.detachedTabs).toEqual([window.tabId]);
    // RED when `detach` stops closing the window: a 200-row run would leave 200.
    expect(chrome.windowsRemoved).toEqual([window.windowId]);
    expect(chrome.commands.every((c) => c.tabId === window.tabId)).toBe(true);
    activeTabUntouched();
    expect(liveKind()).toBeUndefined();
  });

  it("falls back to an unfocused window minimized after, when Chrome refuses state at creation", async () => {
    // RED when the fallback goes: a Chrome refusing `state` would fail every job.
    chrome.rejectWindowState = true;
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB });
    expect(answer(id)).toMatchObject({ status: "success", steps_run: 2 });
    const window = jobWindow();
    expect(window.props).toEqual({ url: "about:blank", focused: false, type: "normal" });
    expect(chrome.windowsUpdated).toEqual([{ id: window.windowId, props: { state: "minimized" } }]);
    expect(chrome.windowsRemoved).toEqual([window.windowId]);
    activeTabUntouched();
  });

  it("closes the window when the job fails", async () => {
    chrome.evaluate = () => {
      throw new Error("page gone");
    };
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB });
    expect(answer(id)).toMatchObject({ status: "failed" });
    const window = jobWindow();
    expect(chrome.windowsRemoved).toEqual([window.windowId]);
    activeTabUntouched();
  });

  it("closes the window when the attach is refused", async () => {
    chrome.attachError = "Cannot access a chrome:// URL";
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB });
    expect(answer(id)).toMatchObject({ status: "failed" });
    expect(chrome.windowsRemoved).toEqual([jobWindow().windowId]);
    activeTabUntouched();
    expect(liveKind()).toBeUndefined();
  });

  it("keeps the window while paused, and closes it on cancel", async () => {
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB, stop_before_seq: 1 });
    expect(answer(id)).toMatchObject({ status: "paused" });
    expect(chrome.windowsRemoved).toEqual([]);
    expect(liveKind()).toBe("replay_paused");
    expect(answer(await host("replay.cancel", { job_id: JOB }))).toEqual({ status: "failed", reason: "cancelled" });
    expect(chrome.windowsRemoved).toEqual([jobWindow().windowId]);
    activeTabUntouched();
  });

  it("a cancel that arrives while the window is still being attached stops the job (cowork #3346)", async () => {
    // RED when the cancel only releases what is held: nothing is yet, and the job ran on.
    const [started, cancelled] = await Promise.all([
      host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB }),
      host("replay.cancel", { job_id: JOB }),
    ]);
    expect(answer(cancelled)).toEqual({ status: "failed", reason: "cancelled" });
    expect(answer(started)).toEqual({ status: "failed", reason: "cancelled" });
    expect(chrome.windowsRemoved).toEqual([jobWindow().windowId]);
    expect(liveKind()).toBeUndefined();
  });

  it("closes the window after the resumed half", async () => {
    await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB, stop_before_seq: 1 });
    expect(answer(await host("replay.resume", { job_id: JOB }))).toMatchObject({ status: "success", steps_run: 2 });
    const window = jobWindow();
    expect(chrome.attachedTabs).toEqual([window.tabId]);
    expect(chrome.windowsRemoved).toEqual([window.windowId]);
    activeTabUntouched();
  });

  it("closes the window when a paused session expires", async () => {
    vi.useFakeTimers();
    await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB, stop_before_seq: 1 });
    await vi.advanceTimersByTimeAsync(PAUSED_SESSION_MAX_MS - 1);
    expect(chrome.windowsRemoved).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(liveKind()).toBeUndefined();
    expect(chrome.windowsRemoved).toEqual([jobWindow().windowId]);
  });

  it("closes the window when Chrome cuts the session", async () => {
    await host("replay.start", { job_id: JOB, steps: STEPS, tab: DEDICATED_TAB, stop_before_seq: 1 });
    const window = jobWindow();
    await onSessionLost(window.tabId, "canceled_by_user");
    await Promise.resolve();
    expect(liveKind()).toBeUndefined();
    expect(chrome.windowsRemoved).toEqual([window.windowId]);
    activeTabUntouched();
  });

  it.each(["new", "active", "", 1, true, null])("refuses tab %j before opening or attaching anything", async (bad) => {
    const id = await host("replay.start", { job_id: JOB, steps: STEPS, tab: bad });
    expect(answer(id)).toEqual({ status: "failed", reason: "invalid_tab" });
    expect(chrome.windowsCreated).toEqual([]);
    expect(chrome.attachedTabs).toEqual([]);
  });
});

describe("replay.start without tab", () => {
  it("still runs in the person's active tab and opens no window", async () => {
    // RED when the default flips to a dedicated window: every existing job
    // (forms, downloads in a signed-in portal) relies on the tab in front.
    const id = await host("replay.start", { job_id: JOB, steps: STEPS });
    expect(answer(id)).toMatchObject({ status: "success" });
    expect(chrome.windowsCreated).toEqual([]);
    expect(chrome.windowsRemoved).toEqual([]);
    expect(chrome.attachedTabs).toEqual([chrome.activeTab]);
    expect(chrome.detachedTabs).toEqual([chrome.activeTab]);
  });
});

describe("readTab", () => {
  it("is undefined when absent, the value for dedicated, null otherwise", () => {
    expect(readTab(undefined)).toBeUndefined();
    expect(readTab("dedicated")).toBe("dedicated");
    expect(readTab("Dedicated")).toBeNull();
    expect(readTab(null)).toBeNull();
  });
});
