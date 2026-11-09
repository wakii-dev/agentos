/**
 * "Hỏi là bay tới" on the stage (R-19), real store and script (jsdom): a question typed in the bar is answered
 * over the office and the camera request goes to the answer's target; follow-ups and quick questions ask in
 * one click; a question not understood leaves the camera alone; the marker goes with the card; an answer
 * never outlives its mode; an answer from the assumption table carries its tag, never "measured".
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { AssumptionSet, WorkFeed } from "@/domain/types";
import { setLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { CommandBar } from "./CommandBar";

const store = () => useStore.getState();
const wrap = () => render(<MemoryRouter initialEntries={["/office"]}><CommandBar /></MemoryRouter>);
const camSeq = () => store().camera.seq;
/** Ask-and-fly is opened from the "Thêm" menu (ui/shell/moreFeatures.ts): the bar's ask face. */
const openAsk = () => act(() => { store().openCommandBar("", "ask"); });

function typeAndAsk(text: string) {
  openAsk();
  const input = screen.getByTestId("command-input");
  fireEvent.change(input, { target: { value: text } });
  fireEvent.keyDown(input, { key: "Enter" });
}

beforeEach(() => {
  const s = store();
  s.setMode("demo");
  s.setPresentation({ active: false, scene: 0 });
  s.setIntro("done");
  s.selectMission("m_today");
  s.seek(60_000);
  s.hoverWorker(null);
  s.closeCommandBar();
  s.setAnswer(null);
});
afterEach(() => { cleanup(); setLocale("vi"); act(() => { store().setAnswer(null); store().setMode("demo"); }); });

describe("asking in Demo", () => {
  it("a question routes to Ask: the button says so; Enter answers over the office and flies to the department", () => {
    wrap();
    openAsk();
    expect(screen.queryByTestId("command-input")).toHaveProperty("value", "");
    expect(screen.queryByTestId("command-mic")).toBeNull(); // no speech API in jsdom: no mic, typing works
    const input = screen.getByTestId("command-input");
    fireEvent.change(input, { target: { value: "Có việc nào sắp trễ hạn không?" } });
    expect(screen.getByTestId("command-composer").getAttribute("data-route")).toBe("question");
    expect(screen.getByTestId("scenario-map").textContent).toContain("camera sẽ bay tới");
    expect(screen.getByTestId("command-start").textContent).toBe("Hỏi");
    const seq = camSeq();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(store().commandBar.open).toBe(false);
    expect(store().commission.phase).toBe("idle");
    const card = screen.getByTestId("ask-answer");
    expect(card.getAttribute("data-ask-target")).toBe("department:finance");
    expect(card.getAttribute("data-ask-kind")).toBe("sla-risk");
    expect(camSeq()).toBe(seq + 1);
    expect(store().camera.department).toBe("finance");
    expect(store().focusedDepartment).toBe("finance");
    expect(screen.getByTestId("ask-question").textContent).toContain("Có việc nào sắp trễ hạn không?");
    expect(screen.getByTestId("ask-figure").textContent).toMatch(/^\d\d:\d\d$/);
    expect(screen.getByTestId("ask-text").textContent).toContain("Cần thêm 2 nhân viên số");
    expect(screen.getByTestId("ask-source").textContent).toMatch(/^Nguồn: .* · số liệu lúc \d\d:\d\d$/);
    expect(screen.getByTestId("ask-follow-ups").querySelectorAll("button")).toHaveLength(2);
    // The card replaces the pill; the words stay in the store.
    expect(screen.queryByTestId("command-pill")).toBeNull();
    expect(store().ask.text).toBe("Có việc nào sắp trễ hạn không?");
  });

  it("a follow-up asks in one click; a quick question in the composer too", () => {
    wrap();
    typeAndAsk("Có việc nào sắp trễ hạn không?");
    const seq = camSeq();
    fireEvent.click(screen.getAllByTestId("ask-follow")[0]);
    expect(screen.getByTestId("ask-answer").getAttribute("data-ask-kind")).toBe("busiest");
    expect(camSeq()).toBe(seq + 1);
    openAsk();
    fireEvent.click(screen.getByTestId("ask-quick-longest-approval"));
    expect(store().commandBar.open).toBe(false);
    expect(screen.getByTestId("ask-answer").getAttribute("data-ask-kind")).toBe("longest-approval");
    expect(screen.getByTestId("ask-text").textContent).toContain("bước kiểm soát");
  });

  it("not understood: says so, three suggestions, the camera stays where it is", () => {
    wrap();
    const seq = camSeq();
    typeAndAsk("Thời tiết Sài Gòn thế nào?");
    const card = screen.getByTestId("ask-answer");
    expect(card.getAttribute("data-ask-kind")).toBe("unknown");
    expect(card.getAttribute("data-ask-target")).toBe("none");
    expect(screen.getByTestId("ask-text").textContent).toContain("Chưa trả lời được câu này");
    expect(screen.getByTestId("ask-suggestions").querySelectorAll("button")).toHaveLength(3);
    expect(screen.queryByTestId("ask-figure")).toBeNull();
    expect(camSeq()).toBe(seq);
  });

  it("a worker's answer marks the worker without opening a profile; closing (button or Esc) lifts the mark", () => {
    wrap();
    const w = store().workers[0];
    typeAndAsk(`${w.baseName ?? w.name} đang làm gì?`);
    expect(screen.getByTestId("ask-answer").getAttribute("data-ask-target")).toBe(`worker:${w.id}`);
    expect(store().camera).toMatchObject({ preset: "worker-closeup", workerId: w.id });
    expect(store().hoveredWorkerId).toBe(w.id);
    expect(store().selectedWorkerId).toBeNull();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("ask-answer")).toBeNull();
    expect(store().hoveredWorkerId).toBeNull();
    expect(screen.getByTestId("command-pill")).toBeTruthy();
    typeAndAsk(`${w.baseName ?? w.name} đang làm gì?`);
    fireEvent.click(screen.getByTestId("ask-close"));
    expect(store().ask.answer).toBeNull();
  });

  it("a mission still goes to the team, and an answer on screen makes way", () => {
    wrap();
    typeAndAsk("Có việc nào sắp trễ hạn không?");
    act(() => { store().openCommandBar(); });
    fireEvent.change(screen.getByTestId("command-input"), { target: { value: store().missions[0].prompt.vi } });
    expect(screen.getByTestId("command-composer").getAttribute("data-route")).toBe("mission");
    fireEvent.click(screen.getByTestId("command-start"));
    expect(store().commission.phase).toBe("briefing");
    expect(store().ask.answer).toBeNull();
  });

  it("the work face (pill, `/`) gives work only: a question there is a mission, and no quick questions", () => {
    wrap();
    act(() => { store().openCommandBar(); });
    expect(screen.getByTestId("command-composer").getAttribute("aria-label")).toBe("Giao việc");
    expect(screen.queryByTestId("ask-quick-longest-approval")).toBeNull();
    fireEvent.change(screen.getByTestId("command-input"), { target: { value: "Có việc nào sắp trễ hạn không?" } });
    expect(screen.getByTestId("command-composer").getAttribute("data-route")).toBe("mission");
    expect(screen.getByTestId("command-start").textContent).toBe("Giao cho đội ngũ");
    fireEvent.click(screen.getByTestId("command-start"));
    expect(store().commission.phase).toBe("briefing");
    expect(store().ask.answer).toBeNull();
  });

  it("English: the same answer in English", () => {
    act(() => { setLocale("en"); });
    wrap();
    typeAndAsk("Which team is busiest?");
    expect(screen.getByTestId("ask-answer").getAttribute("data-ask-kind")).toBe("busiest");
    expect(screen.getByTestId("ask-text").textContent).toMatch(/is the busiest/);
    expect(screen.getByTestId("ask-source").textContent).toMatch(/^Source: .* · figures as of \d\d:\d\d$/);
  });
});

describe("modes", () => {
  it("a Demo answer never stays on screen in Live Mode", () => {
    wrap();
    typeAndAsk("Đội nào đang bận nhất?");
    expect(screen.getByTestId("ask-answer")).toBeTruthy();
    act(() => { store().setMode("live"); });
    expect(screen.queryByTestId("ask-answer")).toBeNull();
    expect(store().ask.answer).toBeNull();
  });

  it("Live: an answer from the assumption table carries \"theo giả định · bản n · ngày\", never \"Đo được\"", () => {
    const set: AssumptionSet = { version: 2, savedAt: "2026-11-07", enteredByRole: "Giám đốc Tài chính", slaTarget: {}, delayRatePerHourUsd: { finance: 10 }, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null };
    const now = Date.now();
    const fin = store().workers.find((w) => w.department === "finance")!;
    const feed: WorkFeed = {
      mode: "live", asOf: now, historyFrom: now - 3_600_000, assumptions: null,
      missing: new Set(["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"]),
      items: [{ id: "r1", groupId: "finance", workerIds: [fin.id], status: "waiting_approval", createdAt: now - 7_200_000, startedAt: now - 7_200_000, finishedAt: null, waitingSince: now - 3_600_000, approverRole: null }],
    };
    act(() => { store().setMode("live"); store().setLiveFeed(feed); useStore.setState({ assumptions: { current: set, history: [set], corrupt: false } }); });
    try {
      wrap();
      typeAndAsk("Chờ đợi đang tốn bao nhiêu?");
      const card = screen.getByTestId("ask-answer");
      expect(card.getAttribute("data-provenance")).toBe("assumed");
      expect(screen.getByTestId("ask-assumed").textContent).toBe("theo giả định · bản 2 · 2026-11-07");
      expect(card.textContent).not.toContain("Đo được");
      expect(screen.getByTestId("ask-source").textContent).toContain("Bảng giả định bản 2, 2026-11-07");
      expect(screen.getByTestId("ask-figure").textContent).toBe("$10,00");
    } finally {
      act(() => { useStore.setState({ assumptions: { current: null, history: [], corrupt: false } }); store().setLiveFeed(null); });
    }
  });
});
