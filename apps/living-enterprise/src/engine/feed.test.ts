/**
 * Contract of the one WorkFeed (spec R-28, T-8): its shape in Demo and in Live, the memo every
 * subscriber relies on, and the Round 3 store slices the Stage R3-1/R3-2 workers call.
 */
import { beforeEach, describe, expect, it } from "vitest";
import { ASSUMABLE_FIELDS, FEED_FIELDS, WORK_STATUSES, type WorkFeed } from "@/domain/types";
import { ASSUMPTIONS_KEY, type AssumptionDraft } from "@/domain/assumptions";
import { EMPTY_LIVE_FEED, selectFeed } from "./feed";
import { signalsOf, SIGNAL_WINDOW_MS } from "./signals";
import { useStore } from "./store";
import { IDLE_DAY, loadAssumptions } from "./storeRound3";

const DRAFT: AssumptionDraft = {
  enteredByRole: "Giám đốc vận hành", slaTarget: { finance: "17:30" }, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null,
};

const initial = useStore.getState();
beforeEach(() => {
  localStorage.clear();
  useStore.setState(initial, true);
});

/** The keys every WorkFeed has, Demo or Live. */
const FEED_KEYS = ["asOf", "assumptions", "historyFrom", "items", "missing", "mode"];

describe("selectFeed — Demo", () => {
  it("has the WorkFeed shape, provenance by mode, and never carries the assumption table", () => {
    useStore.getState().saveAssumptions(DRAFT, Date.UTC(2026, 10, 8));
    const feed = selectFeed(useStore.getState());
    expect(Object.keys(feed).sort()).toEqual(FEED_KEYS);
    expect(feed.mode).toBe("demo");
    expect(feed.assumptions).toBeNull();
    expect(Array.isArray(feed.items)).toBe(true);
    expect(feed.missing).toBeInstanceOf(Set);
    for (const item of feed.items) expect(WORK_STATUSES).toContain(item.status);
  });

  it("keeps its identity while the snapshot does, and follows a new snapshot", () => {
    const a = selectFeed(useStore.getState());
    expect(selectFeed(useStore.getState())).toBe(a);
    useStore.getState().seek(60_000);
    expect(selectFeed(useStore.getState())).not.toBe(a);
  });
});

describe("selectFeed — Live", () => {
  beforeEach(() => useStore.getState().setMode("live"));

  it("before the first read: empty, every field missing, so every number is N/A", () => {
    const feed = selectFeed(useStore.getState());
    expect(feed).toBe(EMPTY_LIVE_FEED);
    expect(feed.items).toEqual([]);
    expect([...feed.missing].sort()).toEqual([...FEED_FIELDS].sort());
    expect(feed.assumptions).toBeNull();
  });

  it("uses the adapter's feed and lays the table in use over it", () => {
    const live: WorkFeed = { mode: "live", asOf: 1_700_000_000_000, items: [], missing: new Set(["waitData", ...ASSUMABLE_FIELDS]), historyFrom: null, assumptions: null };
    useStore.getState().setLiveFeed(live);
    expect(selectFeed(useStore.getState())).toBe(live);

    const saved = useStore.getState().saveAssumptions(DRAFT, Date.UTC(2026, 10, 8));
    const feed = selectFeed(useStore.getState());
    expect(feed.assumptions).toBe(saved);
    expect(feed.missing.has("slaTargets")).toBe(false);
    expect(feed.missing.has("delayRates")).toBe(true);
    expect(feed.missing.has("waitData")).toBe(true);
    expect(selectFeed(useStore.getState())).toBe(feed);
  });

  it("switching to Live drops a feed left from an earlier session", () => {
    useStore.getState().setLiveFeed({ ...EMPTY_LIVE_FEED, asOf: 5 });
    useStore.getState().setMode("demo");
    useStore.getState().setMode("live");
    expect(useStore.getState().liveFeed).toBeNull();
  });
});

describe("signals skeleton", () => {
  it("fixes the window; an empty Live feed has only the company row, every rate N/A", () => {
    expect(SIGNAL_WINDOW_MS).toEqual({ live: 3_600_000, demo: 600_000 });
    const s = signalsOf(EMPTY_LIVE_FEED, [], 0);
    expect(Object.keys(s)).toEqual(["company"]);
    expect(s.company).toMatchObject({ arrivalsPerHour: null, throughputPerHour: null, errorRate: null, lastCompletionAt: null, overload: null, waits: [] });
  });
});

describe("Round 3 store slices", () => {
  it("start in the quiet state", () => {
    const s = useStore.getState();
    expect(s.xray).toEqual({ on: false, lens: "wip" });
    expect(s.ask).toEqual({ text: "", answer: null });
    expect(s.day).toEqual(IDLE_DAY);
    expect(s.whatIf).toBeNull();
    expect(s.split).toBe(false);
    expect(s.proposals).toEqual([]);
    expect(s.liveFeed).toBeNull();
  });

  it("X-Ray keeps its lens unless given one", () => {
    useStore.getState().setXray(true, "bottleneck");
    useStore.getState().setXray(false);
    expect(useStore.getState().xray).toEqual({ on: false, lens: "bottleneck" });
  });

  it("the split view only opens over a What-If, and closes with it", () => {
    useStore.getState().setSplit(true);
    expect(useStore.getState().split).toBe(false);
    useStore.getState().openWhatIf({ groupId: "finance", workers: 4, capacity: 1, budgetUsd: 5000 });
    useStore.getState().setWhatIf({ workers: 6 });
    useStore.getState().setSplit(true);
    expect(useStore.getState()).toMatchObject({ split: true, whatIf: { groupId: "finance", workers: 6 } });
    useStore.getState().closeWhatIf();
    expect(useStore.getState()).toMatchObject({ split: false, whatIf: null });
  });

  it("a proposal opens once and records the choice", () => {
    const s = useStore.getState();
    s.openProposal("risk:finance");
    s.decideProposal("risk:finance", "accepted");
    s.openProposal("risk:finance");
    expect(useStore.getState().proposals).toEqual([{ id: "risk:finance", status: "accepted" }]);
  });

  it("stopping the day puts the mission, playback, autopilot and camera back", () => {
    const s = useStore.getState();
    s.startMission();
    s.seek(90_000);
    s.focusDepartment("finance");
    const before = useStore.getState();
    s.startDay(1_000);
    s.seek(5_000);
    s.setCameraPreset("executive-overview");
    s.stopDay();
    const after = useStore.getState();
    expect(after.day).toEqual(IDLE_DAY);
    expect(after.tMs).toBe(before.tMs);
    expect(after.playback).toBe(before.playback);
    expect(after.autoPilot).toBe(before.autoPilot);
    expect(after.camera.preset).toBe(before.camera.preset);
    expect(after.camera.department).toBe("finance");
    expect(after.camera.seq).toBeGreaterThan(before.camera.seq);
  });

  it("saving the table versions it, keeps the 10 newest in localStorage, and survives a reload", () => {
    const s = useStore.getState();
    expect(s.saveAssumptions({ ...DRAFT, enteredByRole: "" })).toBeNull();
    for (let i = 0; i < 12; i++) s.saveAssumptions(DRAFT, Date.UTC(2026, 10, 8));
    const a = useStore.getState().assumptions;
    expect(a.current?.version).toBe(12);
    expect(a.history.map((x) => x.version)).toEqual([3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
    expect(JSON.parse(localStorage.getItem(ASSUMPTIONS_KEY) ?? "[]")).toHaveLength(10);
    expect(loadAssumptions()).toEqual(a);
    s.pickAssumptions(5);
    expect(useStore.getState().assumptions.current?.version).toBe(5);
  });

  it("an unreadable stored table loads as corrupt with no table", () => {
    localStorage.setItem(ASSUMPTIONS_KEY, "{broken");
    expect(loadAssumptions()).toEqual({ history: [], corrupt: true, current: null });
  });
});
