/**
 * Recording in a new tab, Chrome cutting the session, and the bridge healing
 * itself (spec cowork-recording-reliability T-1: R-1, R-2, R-4, R-5, R-6).
 *
 * Driven through `handleHostMessage` against a fake `chrome` global, so the real
 * `chrome.debugger` adapter in `cdp.ts` runs and "which tab was attached" is
 * observed at the API call, not inferred.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { STEP_BINDING, startRecording } from "../src/record";
import {
  MAX_RECOVERIES,
  REATTACH_DELAYS_MS,
  RECONNECT_MAX_MS,
  connectHost,
  handleHostMessage,
  liveKind,
  onSessionLost,
  onTabReplaced,
  resetForTest,
} from "../src/sw";
import { fakeCdp } from "./fake-cdp";

type Listener<T extends unknown[]> = (...args: T) => void;

export type FakeChrome = {
  /** Frames the extension posted to the host. */
  posted: Array<Record<string, unknown>>;
  /** `tabs.create` calls. */
  created: Array<{ url?: string; active?: boolean }>;
  /** `windows.update(..., {focused: true})` window ids. */
  focused: number[];
  /** `debugger.attach` tab ids, in order. */
  attachedTabs: number[];
  /** `debugger.sendCommand` calls. */
  commands: Array<{ tabId?: number; method: string; params?: object }>;
  /** Tabs that `tabs.get` finds. */
  tabs: Set<number>;
  /** `connectNative` calls. */
  connects: number;
  /** Next attach fails with this message. */
  attachError?: string;
  /** Further attaches fail with these messages, one each, in order. */
  attachErrors: string[];
  /** `tabs.get(id).status` — "complete" unless set. */
  tabStatus: Map<number, string>;
  /** The URL `Page.getFrameTree` reports for the main frame. */
  pageUrl?: string;
  /** Delivers a protocol event to the debugger listeners. */
  emit(tabId: number, method: string, params: object): void;
  /** Ends the current native port, as the host exiting does. */
  disconnect(): void;
  /** Sends a frame from the host on the current port. */
  fromHost(frame: unknown): void;
  /** The tab `tabs.query({active})` would answer — must never be recorded. */
  readonly activeTab: number;
};

let nextTab = 100;

export function installFakeChrome(): FakeChrome {
  const onEvent = new Set<Listener<[{ tabId?: number }, string, object?]>>();
  let portMessage: Listener<[unknown]>[] = [];
  let portDisconnect: Listener<[]>[] = [];
  const runtime: { lastError?: { message: string }; connectNative: unknown } = {
    connectNative: () => {
      fake.connects += 1;
      portMessage = [];
      portDisconnect = [];
      return {
        postMessage: (frame: Record<string, unknown>) => fake.posted.push(frame),
        onMessage: { addListener: (l: Listener<[unknown]>) => portMessage.push(l) },
        onDisconnect: { addListener: (l: Listener<[]>) => portDisconnect.push(l) },
      };
    },
  };
  const fake: FakeChrome = {
    posted: [],
    created: [],
    focused: [],
    attachedTabs: [],
    attachErrors: [],
    tabStatus: new Map<number, string>(),
    commands: [],
    tabs: new Set<number>(),
    connects: 0,
    activeTab: 99,
    emit(tabId, method, params) {
      for (const listener of [...onEvent]) {
        listener({ tabId }, method, params);
      }
    },
    disconnect() {
      for (const listener of [...portDisconnect]) {
        listener();
      }
    },
    fromHost(frame) {
      for (const listener of [...portMessage]) {
        listener(frame);
      }
    },
  };
  fake.tabs.add(fake.activeTab);
  const api = {
    runtime,
    tabs: {
      async create(props: { url?: string; active?: boolean }) {
        fake.created.push(props);
        const id = nextTab++;
        fake.tabs.add(id);
        return { id, windowId: 3, url: props.url };
      },
      async get(id: number) {
        if (!fake.tabs.has(id)) {
          throw new Error(`No tab with id: ${id}.`);
        }
        return { id, status: fake.tabStatus.get(id) ?? "complete" };
      },
      async query() {
        return [{ id: fake.activeTab }];
      },
    },
    windows: {
      async update(id: number, props: { focused?: boolean }) {
        if (props.focused) {
          fake.focused.push(id);
        }
        return { id };
      },
    },
    debugger: {
      attach(target: { tabId: number }, _version: string, callback: () => void) {
        fake.attachedTabs.push(target.tabId);
        const refusal = fake.attachError ?? fake.attachErrors.shift();
        if (refusal) {
          runtime.lastError = { message: refusal };
          fake.attachError = undefined;
          callback();
          runtime.lastError = undefined;
          return;
        }
        callback();
      },
      async sendCommand(target: { tabId?: number }, method: string, params?: object) {
        fake.commands.push({ tabId: target.tabId, method, params });
        if (method === "Runtime.evaluate") {
          return { result: { value: "installed" } };
        }
        if (method === "Page.getFrameTree" && fake.pageUrl) {
          return { frameTree: { frame: { url: fake.pageUrl } } };
        }
        return {};
      },
      async detach() {},
      onEvent: {
        addListener: (l: Listener<[{ tabId?: number }, string, object?]>) => onEvent.add(l),
        removeListener: (l: Listener<[{ tabId?: number }, string, object?]>) => onEvent.delete(l),
      },
    },
  };
  (globalThis as unknown as { chrome: unknown }).chrome = api;
  return fake;
}

export function removeFakeChrome(): void {
  delete (globalThis as unknown as { chrome?: unknown }).chrome;
}

// ── helpers ──────────────────────────────────────────────────────────────────

let chrome: FakeChrome;
let frame = 0;

beforeEach(() => {
  resetForTest();
  chrome = installFakeChrome();
  connectHost();
});

afterEach(() => {
  resetForTest();
  vi.useRealTimers();
  removeFakeChrome();
});

async function host(type: string, body: Record<string, unknown> = {}): Promise<string> {
  const id = `nm_${++frame}`;
  await handleHostMessage(parseHostMessage({ ...body, v: ENVELOPE_VERSION, id, type }));
  return id;
}

function answer(id: string): Record<string, unknown> {
  const done = chrome.posted.filter((f) => f.id === id && f.type === "record.done");
  expect(done).toHaveLength(1);
  return done[0];
}

function stepsOf(id: string): Array<Record<string, unknown>> {
  return answer(id).steps as Array<Record<string, unknown>>;
}

/** Starts a recording and returns the recorded tab. */
async function start(body: Record<string, unknown> = { new_tab: true }): Promise<number> {
  const id = await host("record.start", body);
  const ack = answer(id);
  expect(ack.status).toBe("started");
  return ack.tab_id as number;
}

function report(tab: number, payload: Record<string, unknown>): void {
  chrome.emit(tab, "Runtime.bindingCalled", { name: STEP_BINDING, payload: JSON.stringify(payload) });
}

function navigated(tab: number, url: string): void {
  chrome.emit(tab, "Page.frameNavigated", { frame: { url } });
}

// ── R-1: a new tab, attached by id ───────────────────────────────────────────

describe("record.start opens a new tab and records in it", () => {
  it("creates an active tab, focuses its window and attaches THAT tab — not the active one", async () => {
    const id = await host("record.start", { new_tab: true });
    expect(chrome.created).toEqual([{ url: "about:blank", active: true }]);
    const ack = answer(id);
    expect(ack).toMatchObject({ status: "started", url: "about:blank" });
    expect(typeof ack.tab_id).toBe("number");
    expect(chrome.focused).toEqual([3]);
    expect(chrome.attachedTabs).toEqual([ack.tab_id]);
    expect(chrome.attachedTabs).not.toContain(chrome.activeTab);
  });

  it("reports attach_failed:<msg> and holds no job when Chrome refuses the tab", async () => {
    chrome.attachError = "Cannot access a chrome:// URL";
    const id = await host("record.start", { new_tab: true });
    expect(answer(id)).toMatchObject({
      status: "failed",
      reason: "attach_failed:Cannot access a chrome:// URL",
    });
    expect(liveKind()).toBeUndefined();
  });

  it("refuses a start_url that is not http(s) instead of opening it", async () => {
    const id = await host("record.start", { new_tab: true, start_url: "javascript:alert(1)" });
    expect(answer(id)).toMatchObject({ status: "failed", reason: "invalid_start_url" });
    expect(chrome.created).toEqual([]);
  });
});

// ── R-2: start address and the blank page ────────────────────────────────────

describe("the start address", () => {
  it("opens the tab at start_url and records it once, without navigating again", async () => {
    const url = "https://portal.test/bang-ke";
    const tab = await start({ new_tab: true, start_url: url });
    expect(chrome.created).toEqual([{ url, active: true }]);
    expect(chrome.commands.map((c) => c.method)).not.toContain("Page.navigate");
    // The tab finishing its load at that address is not a second step.
    navigated(tab, url);
    const id = await host("record.stop");
    const steps = stepsOf(id);
    expect(steps.filter((s) => s.action === "navigate")).toEqual([
      expect.objectContaining({ seq: 0, url }),
    ]);
    const events = chrome.posted.filter((f) => f.type === "record.event");
    expect(events).toEqual([expect.objectContaining({ seq: 0, action: "navigate" })]);
  });

  it("never records about:blank — the first step is the address the person typed", async () => {
    const tab = await start();
    navigated(tab, "about:blank");
    navigated(tab, "https://portal.test/login");
    const id = await host("record.stop");
    expect(stepsOf(id)).toEqual([
      expect.objectContaining({ seq: 0, action: "navigate", url: "https://portal.test/login" }),
    ]);
  });

  it("drops every step taken on the blank page, not only its navigate (TD-0606)", async () => {
    const tab = await start();
    navigated(tab, "about:blank");
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "body" }], url: "about:blank" });
    navigated(tab, "https://portal.test/login");
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#login" }] });
    const id = await host("record.stop");
    expect(stepsOf(id).map((s) => s.action)).toEqual(["navigate", "click"]);
    expect(stepsOf(id)[0]).toMatchObject({ seq: 0, url: "https://portal.test/login" });
  });

  it("drops about:blank as a start url in the recorder itself", async () => {
    const session = fakeCdp();
    const recorder = await startRecording(session, { startUrl: "about:blank", openedAtStartUrl: true });
    expect(recorder.steps()).toEqual([]);
    expect(session.sent.map((c) => c.method)).not.toContain("Page.navigate");
  });
});

// ── R-6 on the new-tab path ──────────────────────────────────────────────────

describe("sensitive fields in a new-tab recording", () => {
  it("keep value null and never reach the host", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/login" });
    report(tab, { action: "input", sensitive: true, value: "hunter2", selectors: [] });
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#login" }] });
    const id = await host("record.stop");
    expect(stepsOf(id)[1]).toMatchObject({ action: "input", sensitive: true, value: null });
    expect(JSON.stringify(chrome.posted)).not.toContain("hunter2");
  });
});

// ── R-5: Chrome cutting the session ──────────────────────────────────────────

describe("Chrome detaching the recording tab", () => {
  it("canceled_by_user ends the recording but keeps the steps, with the reason as a notice", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#go" }] });
    await onSessionLost(tab, "canceled_by_user");
    expect(liveKind()).toBeUndefined();
    const id = await host("record.stop");
    expect(answer(id)).toMatchObject({ status: "success", notice: "canceled_by_user" });
    expect(stepsOf(id).map((s) => s.action)).toEqual(["navigate", "click"]);
  });

  it("canceled_by_user with nothing recorded is a failure that says so", async () => {
    const tab = await start();
    await onSessionLost(tab, "canceled_by_user");
    const id = await host("record.stop");
    expect(answer(id)).toMatchObject({ status: "failed", reason: "canceled_by_user" });
  });

  it("target_closed with the tab still there re-attaches and keeps recording", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#one" }] });
    await onSessionLost(tab, "target_closed");
    expect(chrome.attachedTabs).toEqual([tab, tab]);
    expect(liveKind()).toBe("record");
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#two" }] });
    const id = await host("record.stop");
    expect(answer(id).status).toBe("success");
    expect(answer(id).notice).toBeUndefined();
    expect(stepsOf(id).map((s) => [s.seq, s.action])).toEqual([
      [0, "navigate"],
      [1, "click"],
      [2, "click"],
    ]);
    const events = chrome.posted.filter((f) => f.type === "record.event").map((f) => f.seq);
    expect(events).toEqual([0, 1, 2]);
  });

  // G-3, measured on the tax portal: another extension's frame (an autofill
  // menu) cuts the session and refuses re-attach while it is shown.
  const FOREIGN = "Cannot access a chrome-extension:// URL of different extension";

  it("retries with backoff while Chrome refuses the tab, then records on", async () => {
    vi.useFakeTimers();
    const tab = await start({ new_tab: true, start_url: "https://portal.test/login" });
    report(tab, { action: "input", value: "nguoi.dung", selectors: [] });
    chrome.attachErrors.push(FOREIGN, FOREIGN, FOREIGN);
    const recovery = onSessionLost(tab, "target_closed");
    await vi.advanceTimersByTimeAsync(0);
    expect(chrome.attachedTabs).toEqual([tab, tab]); // attempt 1, refused
    await vi.advanceTimersByTimeAsync(249);
    expect(chrome.attachedTabs).toHaveLength(2); // backoff, not a busy loop
    await vi.advanceTimersByTimeAsync(1 + 500 + 1_000);
    await recovery;
    expect(chrome.attachedTabs).toEqual([tab, tab, tab, tab, tab]); // 3 refused + 1 ok
    expect(liveKind()).toBe("record");
    chrome.pageUrl = "https://portal.test/home";
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#menu" }] });
    const id = await host("record.stop");
    expect(answer(id).notice).toBeUndefined();
    expect(stepsOf(id).map((s) => [s.seq, s.action])).toEqual([
      [0, "navigate"],
      [1, "input"],
      [2, "click"],
    ]);
  });

  it("records the page the tab moved to while it was cut", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/login" });
    chrome.pageUrl = "https://portal.test/home";
    await onSessionLost(tab, "target_closed");
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#menu" }] });
    const id = await host("record.stop");
    expect(stepsOf(id).map((s) => [s.seq, s.action, s.url ?? ""])).toEqual([
      [0, "navigate", "https://portal.test/login"],
      [1, "navigate", "https://portal.test/home"],
      [2, "click", expect.any(String)],
    ]);
  });

  it("recovers every cut, not just the first (two target_closed in one sign-in)", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    await onSessionLost(tab, "target_closed");
    await onSessionLost(tab, "target_closed");
    expect(chrome.attachedTabs).toEqual([tab, tab, tab]);
    expect(liveKind()).toBe("record");
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#after" }] });
    const id = await host("record.stop");
    expect(answer(id).notice).toBeUndefined();
    expect(stepsOf(id).map((s) => s.action)).toEqual(["navigate", "click"]);
  });

  it("gives up after the budget with reattach_failed, steps kept", async () => {
    vi.useFakeTimers();
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#one" }] });
    chrome.attachErrors.push(...REATTACH_DELAYS_MS.map(() => FOREIGN));
    const recovery = onSessionLost(tab, "target_closed");
    await vi.advanceTimersByTimeAsync(REATTACH_DELAYS_MS.reduce((a, b) => a + b, 0));
    await recovery;
    expect(chrome.attachedTabs).toHaveLength(1 + REATTACH_DELAYS_MS.length);
    expect(liveKind()).toBeUndefined();
    const id = await host("record.stop");
    expect(answer(id)).toMatchObject({ status: "success", notice: "reattach_failed" });
    expect(stepsOf(id).map((s) => s.action)).toEqual(["navigate", "click"]);
  });

  it("waits for the tab to finish loading before attaching", async () => {
    vi.useFakeTimers();
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    chrome.tabStatus.set(tab, "loading");
    const recovery = onSessionLost(tab, "target_closed");
    await vi.advanceTimersByTimeAsync(1_000);
    expect(chrome.attachedTabs).toEqual([tab]); // not while loading
    chrome.tabStatus.set(tab, "complete");
    await vi.advanceTimersByTimeAsync(100);
    await recovery;
    expect(chrome.attachedTabs).toEqual([tab, tab]);
    expect(liveKind()).toBe("record");
  });

  it("record.stop during a recovery ends it at once, steps kept", async () => {
    vi.useFakeTimers();
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#one" }] });
    chrome.attachErrors.push(...REATTACH_DELAYS_MS.map(() => FOREIGN));
    void onSessionLost(tab, "target_closed");
    await vi.advanceTimersByTimeAsync(10);
    const id = await host("record.stop"); // no timer advanced: must not wait ~8 s
    expect(answer(id)).toMatchObject({ status: "success", notice: "reattach_failed" });
    expect(chrome.attachedTabs.length).toBeLessThan(1 + REATTACH_DELAYS_MS.length);
  });

  it("follows chrome.tabs.onReplaced to the new id — and never attaches another tab", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    report(tab, { action: "click", selectors: [{ strategy: "css", value: "#one" }] });
    const replacement = 555;
    chrome.tabs.delete(tab);
    chrome.tabs.add(replacement);
    await onTabReplaced(replacement, tab);
    expect(chrome.attachedTabs).toEqual([tab, replacement]);
    expect(chrome.attachedTabs).not.toContain(chrome.activeTab);
    // Chrome's own onDetach for the old id arrives late: nothing to do.
    await onSessionLost(tab, "target_closed");
    expect(chrome.attachedTabs).toEqual([tab, replacement]);
    report(replacement, { action: "click", selectors: [{ strategy: "css", value: "#two" }] });
    const id = await host("record.stop");
    expect(answer(id).notice).toBeUndefined();
    expect(stepsOf(id).map((s) => s.action)).toEqual(["navigate", "click", "click"]);
  });

  it("a recording that keeps being cut ends after MAX_RECOVERIES", async () => {
    const tab = await start({ new_tab: true, start_url: "https://portal.test/a" });
    for (let i = 0; i < MAX_RECOVERIES; i += 1) {
      await onSessionLost(tab, "target_closed");
      expect(liveKind()).toBe("record");
    }
    await onSessionLost(tab, "target_closed");
    expect(liveKind()).toBeUndefined();
    const id = await host("record.stop");
    expect(answer(id)).toMatchObject({ status: "success", notice: "reattach_failed" });
  });

  it("target_closed with the tab gone ends as tab_closed", async () => {
    const tab = await start();
    chrome.tabs.delete(tab);
    await onSessionLost(tab, "target_closed");
    expect(chrome.attachedTabs).toEqual([tab]);
    const id = await host("record.stop");
    expect(answer(id)).toMatchObject({ status: "failed", reason: "tab_closed" });
  });
});

// ── R-4: the bridge heals itself ─────────────────────────────────────────────

describe("native port reconnect", () => {
  it("re-dials with backoff 1 s → 2 s → … capped at 30 s, one timer at a time", () => {
    vi.useFakeTimers();
    expect(chrome.connects).toBe(1);
    chrome.disconnect();
    chrome.disconnect(); // a duplicate disconnect must not add a second timer
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(999);
    expect(chrome.connects).toBe(1);
    vi.advanceTimersByTime(1);
    expect(chrome.connects).toBe(2);

    const delays = [2_000, 4_000, 8_000, 16_000, RECONNECT_MAX_MS, RECONNECT_MAX_MS];
    for (const delay of delays) {
      chrome.disconnect();
      vi.advanceTimersByTime(delay - 1);
      const before = chrome.connects;
      vi.advanceTimersByTime(1);
      expect(chrome.connects).toBe(before + 1);
    }
  });

  it("resets the backoff once the host has spoken on the new port", () => {
    vi.useFakeTimers();
    chrome.disconnect();
    vi.advanceTimersByTime(1_000);
    chrome.disconnect();
    vi.advanceTimersByTime(2_000);
    expect(chrome.connects).toBe(3);
    // A frame from the host (even one rejected as malformed) proves the bridge.
    chrome.fromHost({ v: ENVELOPE_VERSION, id: "nm_x", type: "nope" });
    chrome.disconnect();
    vi.advanceTimersByTime(1_000);
    expect(chrome.connects).toBe(4);
  });
});
