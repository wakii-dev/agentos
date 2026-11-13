/**
 * `replay.start {capture: "native"}` end to end through `handleHostMessage`
 * (spec cowork-sheet-row-enrich R-18/R-19, H12 §1–4, §6): every `replay.chunk`
 * goes out under the start's id, in index order, BEFORE the one `replay.done`,
 * which carries `capture` and never `download`; without the flag the old
 * download path runs and no chunk is sent; any other value is refused.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetDetachedTab } from "../src/cdp";
import { CAPTURE_CHUNK_BYTES } from "../src/capture-native";
import { NATIVE_CAPTURE, readCapture } from "../src/host-input";
import { ENVELOPE_VERSION, parseHostMessage } from "../src/native";
import { DOWNLOAD_TIMEOUT_MS } from "../src/replay";
import { connectHost, handleHostMessage, liveKind, resetForTest } from "../src/sw";
import { page } from "./fake-cdp";
import { type FakeChrome, installFakeChrome, removeFakeChrome } from "./fake-chrome";
import { fakePageProtocol } from "./fake-page";

const HREF = "https://www.example.test/posts/123";
const CAPTURE = [{ seq: 0, action: "capture_page" }];
const JOB = "ej_00000000000000c2";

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
  const id = `nm_c${++frame}`;
  await handleHostMessage(parseHostMessage({ ...body, v: ENVELOPE_VERSION, id, type }));
  return id;
}

/** Frames of `types` posted under `id`, in order, envelope stripped of v. */
const framesOf = (id: string, types: string[]) =>
  chrome.posted.filter((f) => f.id === id && types.includes(String(f.type)));

describe("replay.start with capture: native", () => {
  it("sends every chunk under the start's id, in order, before the done that carries capture", async () => {
    chrome.command = fakePageProtocol("x".repeat(CAPTURE_CHUNK_BYTES * 2), HREF).answer;
    const id = await host("replay.start", { job_id: JOB, steps: CAPTURE, tab: "dedicated", capture: NATIVE_CAPTURE });
    const frames = framesOf(id, ["replay.chunk", "replay.done"]);
    expect(frames.map((f) => [f.type, f.index, f.total])).toEqual([
      ["replay.chunk", 0, 3],
      ["replay.chunk", 1, 3],
      ["replay.chunk", 2, 3],
      ["replay.done", undefined, undefined],
    ]);
    // Every chunk on THIS request id, and none on any other.
    expect(chrome.posted.filter((f) => f.type === "replay.chunk").every((f) => f.id === id)).toBe(true);
    const done = frames[3];
    expect(done.status).toBe("success");
    expect(done.capture).toMatchObject({ filename: "page.html", chunks: 3 });
    // RED when both artifacts ride along (H12 §4: exactly one).
    expect("download" in done).toBe(false);
    expect(JSON.parse(JSON.stringify(done))).not.toHaveProperty("download");
    expect(liveKind()).toBeUndefined();
  });

  it("sends the resumed half's chunks under the resume's id", async () => {
    chrome.command = fakePageProtocol("<html></html>", HREF).answer;
    const steps = [{ seq: 0, action: "read_text", result_field: "a", selectors: [{ strategy: "css", value: "#a" }] }, { seq: 1, action: "capture_page" }];
    const start = await host("replay.start", { job_id: JOB, steps, stop_before_seq: 1, capture: NATIVE_CAPTURE });
    expect(framesOf(start, ["replay.done"])[0]).toMatchObject({ status: "paused" });
    const resume = await host("replay.resume", { job_id: JOB });
    expect(framesOf(start, ["replay.chunk"])).toEqual([]);
    expect(framesOf(resume, ["replay.chunk", "replay.done"]).map((f) => f.type)).toEqual(["replay.chunk", "replay.done"]);
    expect(framesOf(resume, ["replay.done"])[0]).toMatchObject({ status: "success", capture: { chunks: 1 } });
  });

  it("refuses too large a page with no chunk", async () => {
    chrome.command = fakePageProtocol("x".repeat(12 * 1024 * 1024), HREF).answer;
    const id = await host("replay.start", { job_id: JOB, steps: CAPTURE, capture: NATIVE_CAPTURE });
    expect(framesOf(id, ["replay.chunk"])).toEqual([]);
    expect(framesOf(id, ["replay.done"])[0]).toMatchObject({ status: "failed", reason: "step_0_capture_too_large" });
  });

  it.each(["Native", "download", "", 1, true, null])("refuses capture %j before attaching anything", async (bad) => {
    const id = await host("replay.start", { job_id: JOB, steps: CAPTURE, tab: "dedicated", capture: bad });
    const done = framesOf(id, ["replay.done"]);
    expect(done.map(({ v: _v, id: _id, type: _t, ...body }) => body)).toEqual([{ status: "failed", reason: "invalid_capture" }]);
    expect(chrome.windowsCreated).toEqual([]);
    expect(chrome.attachedTabs).toEqual([]);
  });
});

describe("replay.start without capture (an older host, R-19)", () => {
  it("saves the page through Chrome Downloads and sends no chunk", async () => {
    vi.useFakeTimers();
    const clicked: string[] = [];
    chrome.evaluate = (expression) => {
      if (expression.includes("link.download")) {
        clicked.push(expression);
        return { url: "blob:x", bytes: 10 };
      }
      return page({})(expression);
    };
    const started = host("replay.start", { job_id: JOB, steps: CAPTURE });
    await vi.advanceTimersByTimeAsync(DOWNLOAD_TIMEOUT_MS);
    const id = await started;
    // The download path ran (and, with no file in this fake, timed out by name).
    expect(clicked).toHaveLength(1);
    expect(framesOf(id, ["replay.done"])[0]).toMatchObject({ status: "failed", reason: "step_0_download_timeout" });
    expect(chrome.posted.filter((f) => f.type === "replay.chunk")).toEqual([]);
    expect(chrome.commands.some((c) => c.method === "Runtime.callFunctionOn")).toBe(false);
  });
});

describe("readCapture", () => {
  it("is undefined when absent, \"native\" for native, null otherwise", () => {
    expect(readCapture(undefined)).toBeUndefined();
    expect(readCapture("native")).toBe("native");
    expect(readCapture("NATIVE")).toBeNull();
    expect(readCapture(null)).toBeNull();
  });
});
