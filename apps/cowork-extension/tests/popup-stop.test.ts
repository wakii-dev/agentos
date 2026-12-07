/**
 * The toolbar popup's status and "Dừng" (#2658), driven through the real
 * service worker against the shared fake `chrome`.
 *
 * "Dừng" must end a job exactly as Chrome's "Cancel" bar does: the tab is
 * detached, the slot is free, and the host still gets ONE answer per
 * instruction — from the job itself, never a second one from the popup.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetDetachedTab } from "../src/cdp";
import { SETTLED_MS } from "../src/host-port";
import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { STEP_BINDING } from "../src/record";
import {
  connectHost,
  handleHostMessage,
  liveKind,
  popup,
  resetForTest,
} from "../src/sw";
import type { PopupStatus } from "../src/popup-status";
import { page } from "./fake-cdp";
import { type FakeChrome, installFakeChrome, removeFakeChrome } from "./fake-chrome";

const css = (value: string) => [{ strategy: "css", value }];

const STEPS = [
  { seq: 0, action: "navigate", url: "https://portal.test/to-khai" },
  { seq: 1, action: "input", value: "10/2026", selectors: css("#ky") },
  { seq: 2, action: "select", value: "Q3", selectors: css("#quy") },
  { seq: 3, action: "click", description_user: "Gửi tờ khai", selectors: css("#gui") },
];

let chrome: FakeChrome;
let frame = 0;

beforeEach(() => {
  resetForTest();
  chrome = installFakeChrome();
  chrome.evaluate = page({ text: "OK" });
  // The navigate step waits for `load`; the fake page loads at once.
  chrome.command = (method) => {
    if (method === "Page.navigate") chrome.emit(chrome.activeTab, "Page.loadEventFired", {});
    return undefined;
  };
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

function done(id: string, type = "replay.done"): Array<Record<string, unknown>> {
  return chrome.posted.filter((f) => f.id === id && f.type === type);
}

describe("popup status", () => {
  it("reports the bridge as connected only once it is more than an open port", () => {
    const opened = Date.now();
    expect(popup.status(opened)).toEqual({ connected: false });
    expect(popup.status(opened + SETTLED_MS + 50)).toEqual({ connected: true });
    chrome.disconnect();
    expect(popup.status(opened + SETTLED_MS + 50)).toEqual({ connected: false });
  });

  it("is connected at once after the host spoke on the port", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    chrome.fromHost({ not: "a frame" });
    expect(popup.status().connected).toBe(true);
  });

  it("ignores anything that is not a popup request", async () => {
    await host("replay.start", { job_id: "ej_1", steps: STEPS, stop_before_seq: 3 });
    expect(await popup.handle({ type: "replay.cancel" })).toBeUndefined();
    expect(liveKind()).toBe("replay_paused");
  });
});

describe("popup.stop", () => {
  it("stops a running replay mid-way; the replay itself answers once, as failed", async () => {
    let seen: PopupStatus | undefined;
    const answer = page({ text: "OK" });
    chrome.evaluate = (expression, field) => {
      if (!seen && expression.includes('"#quy"')) {
        seen = popup.status();
        void popup.handle({ type: "popup.stop" });
      }
      return answer(expression, field);
    };
    const id = await host("replay.start", { steps: STEPS });

    expect(seen?.job).toEqual({
      kind: "replay",
      progress: { total: 4, step: 3, label: "Chọn", site: "portal.test" },
    });
    expect(chrome.detachedTabs).toContain(chrome.activeTab);
    expect(liveKind()).toBeUndefined();
    const answers = done(id);
    expect(answers).toHaveLength(1);
    expect(answers[0]).toMatchObject({ status: "failed" });
    expect(String(answers[0].reason)).toContain("session_detached");
    // RED when the stop does not cut the run: the submit would still be clicked.
    expect(chrome.posted.some((f) => f.type === "replay.event" && f.seq === 3)).toBe(false);
  });

  it("ends a paused replay: a later resume answers not_paused", async () => {
    const start = await host("replay.start", { job_id: "ej_2", steps: STEPS, stop_before_seq: 3 });
    expect(done(start)[0]).toMatchObject({ status: "paused" });
    expect(popup.status().job).toEqual({
      kind: "replay_paused",
      progress: { total: 4, step: 3, label: "Chọn", site: "portal.test" },
    });

    const after = await popup.handle({ type: "popup.stop" });
    expect(after?.job).toBeUndefined();
    expect(chrome.detachedTabs).toContain(chrome.activeTab);
    const resume = await host("replay.resume", { job_id: "ej_2" });
    expect(done(resume)).toEqual([expect.objectContaining({ status: "failed", reason: "not_paused" })]);
  });

  it("ends a recording like Chrome's Cancel: record.stop still gets the steps", async () => {
    const start = await host("record.start", { new_tab: true, start_url: "https://portal.test/a" });
    const tab = done(start, "record.done")[0].tab_id as number;
    chrome.emit(tab, "Runtime.bindingCalled", {
      name: STEP_BINDING,
      payload: JSON.stringify({ action: "click", selectors: css("#go") }),
    });
    expect(popup.status().job).toEqual({ kind: "record", progress: { total: 2, step: 0 } });

    await popup.handle({ type: "popup.stop" });
    expect(liveKind()).toBeUndefined();
    expect(chrome.detachedTabs).toContain(tab);
    const stop = await host("record.stop");
    const [answer] = done(stop, "record.done");
    expect(answer).toMatchObject({ status: "success", notice: "canceled_by_user" });
    expect((answer.steps as Array<{ action: string }>).map((s) => s.action)).toEqual(["navigate", "click"]);
  });

  it("does nothing with no job in flight", async () => {
    expect(await popup.handle({ type: "popup.stop" })).toEqual({ connected: false });
    expect(chrome.detachedTabs).toEqual([]);
  });
});
