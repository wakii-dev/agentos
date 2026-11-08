// @vitest-environment node
import { describe, expect, it } from "vitest";
import type { FeedField, WorkFeed, WorkItem, WorkStatus } from "@/domain/types";
import { DEMO_WORKERS } from "@/demo/workers";
import { ambientAt, QUIET_MS, AMBIENT_SEED, isQuiet } from "./ambient";
import { EMPTY_LIVE_FEED } from "./feed";

const NOW = Date.parse("2026-11-06T14:00:00+07:00");
const MIN = 60_000;
let n = 0;
const item = (status: WorkStatus, o: Partial<WorkItem> = {}): WorkItem => ({ id: `i${n++}`, groupId: "finance", workerIds: [], status, createdAt: null, startedAt: null, finishedAt: null, waitingSince: null, ...o });
const feed = (items: WorkItem[], o: Partial<WorkFeed> = {}): WorkFeed => ({ mode: "live", asOf: NOW, items, missing: new Set<FeedField>(), historyFrom: null, assumptions: null, ...o });

describe("isQuiet: no real work for two minutes (spec R-22)", () => {
  it("an empty feed that was read is quiet", () => expect(isQuiet(feed([]), NOW)).toBe(true));
  it("a feed that was not read, or has no runs, says nothing about the office: not quiet", () => {
    expect(isQuiet(EMPTY_LIVE_FEED, NOW)).toBe(false);
    expect(isQuiet(feed([], { asOf: 0 }), NOW)).toBe(false);
    expect(isQuiet(feed([], { missing: new Set<FeedField>(["runs"]) }), NOW)).toBe(false);
  });
  it.each(["running", "queued", "waiting_approval", "waiting_data", "waiting_login"] as const)("a %s item is open work", (status) => {
    expect(isQuiet(feed([item(status)]), NOW)).toBe(false);
  });
  it("finished or failed work keeps the office awake for exactly two minutes", () => {
    for (const status of ["done", "failed"] as const) {
      expect(isQuiet(feed([item(status, { finishedAt: NOW - QUIET_MS + 1 })]), NOW), `${status} just inside`).toBe(false);
      expect(isQuiet(feed([item(status, { finishedAt: NOW - QUIET_MS })]), NOW), `${status} at the edge`).toBe(true);
      expect(isQuiet(feed([item(status, { finishedAt: NOW - 3 * MIN })]), NOW), `${status} three minutes ago`).toBe(true);
    }
    expect(QUIET_MS).toBe(2 * MIN);
  });
  it("background work never counts: it is what goes quiet", () => {
    expect(isQuiet(feed([item("running", { ambient: true }), item("done", { ambient: true, finishedAt: NOW - 1000 })]), NOW)).toBe(true);
  });
  it("a finished item with no finish time is not a reason to stay awake (it says nothing)", () => {
    expect(isQuiet(feed([item("done")]), NOW)).toBe(true);
  });
});

describe("ambientAt: a quiet office stays still", () => {
  const busy = new Set<string>();
  const t = 7 * 60_000;
  it("moves people and sends packets when the feed is busy", () => {
    const frame = ambientAt(t, DEMO_WORKERS, busy, AMBIENT_SEED, false);
    expect(Object.keys(frame.states).length).toBeGreaterThan(0);
    expect(frame.links.length).toBeGreaterThan(0);
  });
  it("returns nothing at all when quiet: nobody leaves a desk, no packet travels, at any moment", () => {
    for (let ms = 0; ms < 10 * 60_000; ms += 7_000) {
      const frame = ambientAt(ms, DEMO_WORKERS, busy, AMBIENT_SEED, true);
      expect(frame.states, `at ${ms}`).toEqual({});
      expect(frame.links, `at ${ms}`).toEqual([]);
    }
  });
  it("is the same as before when `quiet` is left out", () => {
    expect(ambientAt(t, DEMO_WORKERS, busy)).toEqual(ambientAt(t, DEMO_WORKERS, busy, AMBIENT_SEED, false));
  });
});
