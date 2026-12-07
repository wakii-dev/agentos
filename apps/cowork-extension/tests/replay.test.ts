import { describe, expect, it } from "vitest";

import type { CompletedDownload, DownloadWatcher } from "../src/downloads";
import {
  LOGIN_URL_HINTS,
  MAX_READ_TEXT_CHARS,
  detectLogin,
  normalizeReadText,
  replay,
  replayUntil,
  resolverSource,
  systemName,
} from "../src/replay";
import { LOGIN_PHASE_END, type Step } from "../src/steps";
import { LOGIN_WANTED, NO_LOGIN, fakeCdp, page } from "./fake-cdp";

const watcher = (done: CompletedDownload | null): DownloadWatcher => ({
  waitForCompleted: async () => done,
});

const completed: CompletedDownload = {
  id: 42,
  path: "/Users/an/Downloads/bang-ke-2026-10-17.xlsx",
  bytes: 4096,
};

describe("a replay in the person's own session", () => {
  it("skips the sign-in and runs the rest", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const steps: Step[] = [
      { seq: 0, action: "navigate", url: "https://hoadondientu.gdt.gov.vn/login" },
      { seq: 1, action: "input", value: null, sensitive: true },
      { seq: 2, action: LOGIN_PHASE_END },
      { seq: 3, action: "click", selectors: [{ strategy: "css", value: "#bang-ke" }] },
    ];
    const outcome = await replay(session, { steps });
    expect(outcome).toEqual({ status: "success", download: undefined, steps_run: 1, steps_skipped: 3 });
    // The login steps were never attempted: no navigation to /login happened.
    const navigated = session.sent.filter((call) => call.method === "Page.navigate");
    expect(navigated).toHaveLength(0);
    // The click was a real mouse gesture at the element's centre.
    const mouse = session.sent.filter((call) => call.method === "Input.dispatchMouseEvent");
    expect(mouse.map((call) => call.params?.type)).toEqual(["mousePressed", "mouseReleased"]);
    expect(mouse[0].params).toMatchObject({ x: 10, y: 20, button: "left" });
  });

  it("types a value the server resolved, then fires input and change", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        {
          seq: 0,
          action: "input",
          value: "${ky_bao_cao}",
          dynamic: true,
          selectors: [{ strategy: "css", value: "#period" }],
        },
      ],
      dynamicParams: { ky_bao_cao: "10/2026" },
    });
    expect(outcome.status).toBe("success");
    const typed = session.sent.find((call) => call.method === "Input.insertText");
    expect(typed?.params).toEqual({ text: "10/2026" });
  });

  it("reports the file Chrome wrote, and never tries to choose the folder", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        { seq: 0, action: "click", selectors: [{ strategy: "css", value: "#tai-ve" }] },
        { seq: 1, action: "download", filename_pattern: "bang-ke-*.xlsx" },
      ],
      downloads: watcher(completed),
    });
    // The host gets the id, the absolute path and the size — enough to verify
    // the file and move it into the granted folder (AD-1).
    expect(outcome).toMatchObject({ status: "success", download: completed });
    // RED when a download-folder command comes back: neither is reachable from
    // a tab-scoped `chrome.debugger` session, so sending one failed the job on
    // every real browser while this fake accepted it happily — the exact seam
    // that made the defect invisible to 75 unit tests.
    expect(session.sent.filter((call) => call.method.endsWith("setDownloadBehavior"))).toEqual([]);
  });

  it("fails loudly when a download step has nowhere to observe downloads", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, { steps: [{ seq: 0, action: "download" }] });
    expect(outcome).toEqual({ status: "failed", reason: "download_watcher_missing", failed_step_seq: 0 });
  });

  it("reports a download that never finishes rather than claiming success", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [{ seq: 0, action: "download" }],
      downloads: watcher(null),
    });
    expect(outcome).toEqual({ status: "failed", reason: "step_0_download_timeout", failed_step_seq: 0 });
  });
});

describe("a session that has lapsed", () => {
  it("stops the job as login_required and names the system", async () => {
    // RED when detectLogin is dropped: the replay would click into a login page
    // and report success with no file, which is the silent-wrong this closes.
    const session = fakeCdp({ evaluate: page({ login: LOGIN_WANTED }) });
    const outcome = await replay(session, {
      steps: [{ seq: 0, action: "click", selectors: [{ strategy: "css", value: "#x" }] }],
    });
    expect(outcome).toEqual({ status: "login_required", system: "Hoá đơn điện tử", at_seq: 0 });
  });

  it("is detected from the DOM, not from an HTTP status", async () => {
    const session = fakeCdp({ evaluate: () => ({ password: true, otp: false, url: "https://p.test/report", title: "" }) });
    expect(await detectLogin(session)).toEqual({ required: true, system: "p.test" });

    const otp = fakeCdp({ evaluate: () => ({ password: false, otp: true, url: "https://p.test/x", title: "CQT" }) });
    // A code field alone is a step INSIDE the flow, not a lapsed session: the
    // person is signed in (no password field, not a sign-in address).
    expect(await detectLogin(otp)).toEqual({ required: false, manualInput: true, system: "CQT" });

    const fine = fakeCdp({ evaluate: () => NO_LOGIN });
    expect(await detectLogin(fine)).toEqual({ required: false });
  });

  it.each(LOGIN_URL_HINTS)("treats %s in the path as a sign-in page", async (hint) => {
    const session = fakeCdp({
      evaluate: () => ({ password: false, otp: false, url: `https://p.test${hint}?next=1`, title: "P" }),
    });
    expect((await detectLogin(session)).required).toBe(true);
  });

  it("asks a person when a sensitive field has nothing to type", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        {
          seq: 0,
          action: "input",
          value: null,
          sensitive: true,
          selectors: [{ strategy: "css", value: "#otp" }],
        },
      ],
    });
    expect(outcome).toEqual({ status: "login_required", system: "Hoá đơn điện tử", at_seq: 0 });
  });

  it("never puts a url in the system name", () => {
    expect(systemName("  Hoá đơn   điện tử ", "https://x/y?token=abc")).toBe("Hoá đơn điện tử");
    expect(systemName("", "https://hoadondientu.gdt.gov.vn/a?token=abc")).toBe(
      "hoadondientu.gdt.gov.vn",
    );
    expect(systemName("", "not a url")).toBe("hệ thống");
  });
});

describe("what this build refuses to improvise", () => {
  it("refuses new_page by name when this session cannot follow a popup", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, { steps: [{ seq: 0, action: "new_page", url: "https://p.test/s", page_index: 1 }] });
    expect(outcome).toEqual({ status: "failed", reason: "unsupported_action:new_page", failed_step_seq: 0 });
  });

  it("refuses a recording with a screenshot step before running ANY step (R-9)", async () => {
    // RED when the refusal moves back into the loop (the click and the download
    // would run first, then stop) or when screenshot becomes "replayable" here
    // and is skipped: this lane cannot take the picture the workflow attaches.
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        { seq: 0, action: "click", selectors: [{ strategy: "css", value: "#tra-cuu" }] },
        { seq: 1, action: "download" },
        { seq: 2, action: "screenshot" },
      ],
      downloads: watcher(completed),
    });
    expect(outcome).toEqual({ status: "failed", reason: "unsupported_action:screenshot", failed_step_seq: 2 });
    expect(session.sent).toEqual([]);
  });

  it("refuses a held run (R-13) whose screenshot sits after the commit point, before filling", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replayUntil(session, {
      steps: [
        { seq: 0, action: "input", value: "1", selectors: [{ strategy: "css", value: "#a" }] },
        { seq: 1, action: "click", selectors: [{ strategy: "css", value: "#gui" }] },
        { seq: 2, action: "screenshot" },
      ],
    }, 1);
    expect(outcome).toEqual({ status: "failed", reason: "unsupported_action:screenshot", failed_step_seq: 2 });
    expect(session.sent.filter((call) => call.method === "Input.insertText")).toEqual([]);
  });

  it("does not count a step a test replay never reaches", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        { seq: 0, action: "click", selectors: [{ strategy: "css", value: "#x" }] },
        { seq: 1, action: "click", selectors: [{ strategy: "css", value: "#gui" }] },
        { seq: 2, action: "screenshot" },
      ],
      testMode: true,
      testStopBeforeSeq: 1,
    });
    expect(outcome).toMatchObject({ status: "success", steps_run: 1, stopped_before_seq: 1 });
  });

  it("refuses a step with no selector", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, { steps: [{ seq: 0, action: "click" }] });
    expect(outcome).toEqual({ status: "failed", reason: "step_0_no_selector", failed_step_seq: 0 });
  });

  it("reports an element it could not find, after waiting", async () => {
    const session = fakeCdp({ evaluate: page({ box: null }) });
    const outcome = await replay(session, {
      steps: [
        {
          seq: 0,
          action: "click",
          timeout_seconds: 1,
          selectors: [{ strategy: "css", value: "#gone" }],
        },
      ],
    });
    expect(outcome).toEqual({ status: "failed", reason: "step_0_element_not_found", failed_step_seq: 0 });
  });

  it("reports a missing dynamic value instead of typing nothing", async () => {
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        {
          seq: 0,
          action: "input",
          value: "${ky}",
          selectors: [{ strategy: "css", value: "#period" }],
        },
      ],
    });
    expect(outcome).toEqual({ status: "failed", reason: "dynamic_param_missing:ky", failed_step_seq: 0 });
  });

  it("never throws — a thrown error would leave the job with no report", async () => {
    const exploding = fakeCdp({ evaluate: () => new Error("page blew up") });
    const outcome = await replay(exploding, {
      steps: [{ seq: 0, action: "click", selectors: [{ strategy: "css", value: "#x" }] }],
    });
    expect(outcome.status).toBe("failed");
  });
});

describe("selector resolution", () => {
  it("tries the strategies in recorded order, most stable first", () => {
    const source = resolverSource([
      { strategy: "data-testid", value: "go" },
      { strategy: "css", value: "#go" },
    ]);
    const order = JSON.parse(source.slice(source.lastIndexOf("})(") + 3, source.length - 1)) as Array<{
      strategy: string;
    }>;
    expect(order.map((item) => item.strategy)).toEqual(["data-testid", "css"]);
    // A selector value is embedded as JSON, never concatenated — a value with a
    // quote in it must not become page code.
    const hostile = resolverSource([{ strategy: "text", value: '"); alert(1); ("' }]);
    expect(hostile).toContain(JSON.stringify('"); alert(1); ("'));
  });
});

describe("reading the result back (R-8 read_text)", () => {
  const readStep = (seq: number, field: string, timeout?: number): Step => ({
    seq,
    action: "read_text",
    result_field: field,
    selectors: [{ strategy: "css", value: `#${field}` }],
    ...(timeout ? { timeout_seconds: timeout } : {}),
  });

  it("returns the recorded element's text under its result_field, normalised", async () => {
    // RED when read_text is not replayable: the outcome is
    // `unsupported_action:read_text` and the server gets no result.
    const session = fakeCdp({ evaluate: page({}) });
    const outcome = await replay(session, {
      steps: [
        { seq: 0, action: "click", selectors: [{ strategy: "css", value: "#gui" }] },
        readStep(1, "so_hoa_don"),
      ],
    });
    expect(outcome).toEqual({
      status: "success",
      download: undefined,
      steps_run: 2,
      steps_skipped: 0,
      result: { so_hoa_don: "Số hoá đơn: 0001234" },
    });
  });

  it("collects every read_text step, and omits `result` when none ran", async () => {
    const session = fakeCdp({ evaluate: page({ text: "OK" }) });
    const outcome = await replay(session, { steps: [readStep(0, "a"), readStep(1, "b")] });
    expect(outcome).toMatchObject({ status: "success", result: { a: "OK", b: "OK" } });

    const plain = await replay(fakeCdp({ evaluate: page({}) }), {
      steps: [{ seq: 0, action: "click", selectors: [{ strategy: "css", value: "#x" }] }],
    });
    expect(plain).not.toHaveProperty("result");
  });

  it("fails by name when the element is not there", async () => {
    const session = fakeCdp({ evaluate: page({ box: null }) });
    const outcome = await replay(session, { steps: [readStep(4, "so_hoa_don", 1)] });
    expect(outcome).toEqual({ status: "failed", reason: "step_4_element_not_found", failed_step_seq: 4 });
  });

  it("fails by name when the element vanished between locate and read", async () => {
    const session = fakeCdp({ evaluate: page({ text: null }) });
    const outcome = await replay(session, { steps: [readStep(2, "x")] });
    expect(outcome).toEqual({ status: "failed", reason: "step_2_element_not_found", failed_step_seq: 2 });
  });

  it("refuses an empty answer instead of reporting success with nothing", async () => {
    // RED when the empty check goes: the server would get "" and its
    // non-empty-string check would fail the run far from the cause.
    const session = fakeCdp({ evaluate: page({ text: " \n\t " }) });
    const outcome = await replay(session, { steps: [readStep(5, "x")] });
    expect(outcome).toEqual({ status: "failed", reason: "step_5_result_empty", failed_step_seq: 5 });
  });

  it("checks the session before reading, like every other step", async () => {
    const session = fakeCdp({ evaluate: page({ login: LOGIN_WANTED }) });
    const outcome = await replay(session, { steps: [readStep(0, "x")] });
    expect(outcome).toEqual({ status: "login_required", system: "Hoá đơn điện tử", at_seq: 0 });
    expect(
      session.sent.some((call) => String(call.params?.expression ?? "").includes("innerText")),
    ).toBe(false);
  });

  it("caps the text by code point, never splitting a surrogate pair", () => {
    expect(normalizeReadText("  a \n\n b  ")).toBe("a b");
    const long = "😀".repeat(MAX_READ_TEXT_CHARS + 10);
    const capped = normalizeReadText(long);
    expect(Array.from(capped)).toHaveLength(MAX_READ_TEXT_CHARS);
    expect(capped.endsWith("😀")).toBe(true);
  });
});
