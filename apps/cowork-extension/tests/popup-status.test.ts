/**
 * What the toolbar popup says (#2658): the bridge, the job, the step — pure,
 * no browser.
 */
import { describe, expect, it } from "vitest";

import { SETTLED_MS, isConnected } from "../src/host-port";
import {
  ACTION_TEXT,
  advance,
  popupView,
  progressOf,
  readPopupRequest,
  siteOf,
  stepLabel,
} from "../src/popup-status";
import { RECORDED_ACTIONS, type Step } from "../src/steps";

describe("isConnected", () => {
  it("is not connected on a port that merely exists — the app may be closed", () => {
    expect(isConnected({ open: true, heard: false, openedAt: 1_000 }, 1_000 + SETTLED_MS - 1)).toBe(false);
  });

  it("is connected once the host spoke, or the port stayed open", () => {
    expect(isConnected({ open: true, heard: true, openedAt: 1_000 }, 1_000)).toBe(true);
    expect(isConnected({ open: true, heard: false, openedAt: 1_000 }, 1_000 + SETTLED_MS)).toBe(true);
  });

  it("is never connected without a port", () => {
    expect(isConnected({ open: false, heard: true, openedAt: 0 }, 99_999)).toBe(false);
  });
});

describe("readPopupRequest", () => {
  it("accepts the two popup requests and nothing else", () => {
    expect(readPopupRequest({ type: "popup.status" })).toEqual({ type: "popup.status" });
    expect(readPopupRequest({ type: "popup.stop", extra: 1 })).toEqual({ type: "popup.stop" });
    for (const raw of [null, undefined, "popup.stop", {}, { type: "replay.start" }, { type: "replay.cancel" }]) {
      expect(readPopupRequest(raw)).toBeNull();
    }
  });
});

describe("step words", () => {
  it("has a phrase for every recorded action", () => {
    // RED when an action is added to the schema without words for the popup.
    expect(Object.keys(ACTION_TEXT).sort()).toEqual([...RECORDED_ACTIONS].sort());
  });

  it("prefers the person's own description and never shows the recorder's note", () => {
    expect(stepLabel({ action: "click", description_user: "  Bấm Tra cứu  " })).toBe("Bấm Tra cứu");
    const auto = { action: "navigate", description_auto: "navigate https://portal.test/" } as Step;
    expect(stepLabel(auto)).toBe("Mở trang");
    expect(stepLabel({ action: "click", description_user: "x".repeat(200) })).toHaveLength(80);
  });

  it("names the site by host only, for http(s) URLs", () => {
    expect(siteOf("https://hoadondientu.gdt.gov.vn/tra-cuu?ma=1")).toBe("hoadondientu.gdt.gov.vn");
    expect(siteOf("http://127.0.0.1:8099/")).toBe("127.0.0.1:8099");
    for (const raw of ["about:blank", "javascript:alert(1)", "not a url", "", 7, undefined]) {
      expect(siteOf(raw)).toBeUndefined();
    }
  });
});

describe("progress", () => {
  const steps: Step[] = [
    { seq: 0, action: "navigate", url: "https://portal.test/login" },
    { seq: 1, action: "input" },
    { seq: 5, action: "click", description_user: "Gửi tờ khai" },
  ];

  it("starts at step 0 with the first navigate's site", () => {
    expect(progressOf(steps)).toEqual({ total: 3, step: 0, site: "portal.test" });
    expect(progressOf([{ seq: 0, action: "click" }])).toEqual({ total: 1, step: 0, site: undefined });
  });

  it("moves by seq, so a resumed half counts on", () => {
    const progress = progressOf(steps);
    advance(progress, steps, 5);
    expect(progress).toMatchObject({ step: 3, label: "Gửi tờ khai" });
    advance(progress, steps, 42);
    expect(progress).toMatchObject({ step: 3, label: "Gửi tờ khai" });
  });
});

describe("popupView", () => {
  it("says it is checking before the worker answered", () => {
    expect(popupView(null)).toEqual({ connection: { ok: false, text: "Đang kiểm tra…" }, stop: false });
  });

  it("says where to go when the app is not connected, with no Stop", () => {
    const view = popupView({ connected: false });
    expect(view.connection).toEqual({ ok: false, text: "Chưa nối với app Cowork" });
    expect(view.hint).toContain("Máy này");
    expect(view.job?.title).toBe("Không có việc nào đang chạy");
    expect(view.stop).toBe(false);
  });

  it("shows a replay's step, site and share done, with Stop", () => {
    const view = popupView({
      connected: true,
      job: { kind: "replay", progress: { total: 8, step: 2, label: "Nhập ô", site: "portal.test" } },
    });
    expect(view.hint).toBeUndefined();
    expect(view.job).toEqual({
      title: "Đang chạy lại các bước đã dạy",
      detail: "Bước 2/8 · Nhập ô",
      site: "portal.test",
      percent: 25,
    });
    expect(view.stop).toBe(true);
    expect(view.note).toContain("Cancel");
  });

  it("says a paused replay waits for the decision in the app", () => {
    const view = popupView({ connected: true, job: { kind: "replay_paused", progress: { total: 6, step: 4 } } });
    expect(view.job?.title).toBe("Đang chờ anh chị xác nhận gửi biểu mẫu");
    expect(view.note).toContain("cửa sổ của app Cowork");
    expect(view.stop).toBe(true);
  });

  it("counts a recording's steps and a replay not started yet", () => {
    const recording = popupView({ connected: true, job: { kind: "record", progress: { total: 3, step: 0 } } });
    expect(recording.job).toMatchObject({ title: "Đang ghi thao tác", detail: "Đã ghi 3 bước" });
    expect(recording.note).toContain("Các bước đã ghi vẫn được giữ");
    expect(popupView({ connected: true, job: { kind: "replay", progress: { total: 4, step: 0 } } }).job)
      .toMatchObject({ detail: "Chuẩn bị 4 bước", percent: 0 });
  });
});
