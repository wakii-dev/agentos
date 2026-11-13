import { describe, expect, it, vi } from "vitest";
import type { WorkStatus } from "@/domain/types";
import type { RunGroupIndex } from "./liveMapping";
import {
  RUNS_MAX_PAGES, RUNS_PAGE_SIZE, isRunPage, mapRun, parseTime, readRuns, workStatusOfRun, type PortalRunBrief,
} from "./liveRuns";

const groups: RunGroupIndex = new Map([
  ["wf_fin", { workerIds: ["A", "B"], groupId: "finance" }],
  ["wf_mixed", { workerIds: ["C", "D"], groupId: null }],
]);

const T0 = "2026-11-08T09:00:00+07:00";
const T0_MS = Date.parse(T0);
const run = (over: Partial<PortalRunBrief> = {}): PortalRunBrief => ({
  run_id: "r1", workflow_id: "wf_fin", status: "running", started_at: T0, finished_at: null, ...over,
});

describe("isRunPage", () => {
  it("accepts the v2 envelope and rejects anything else", () => {
    expect(isRunPage({ items: [run()], page: 1, page_size: 100, total: 1 })).toBe(true);
    expect(isRunPage({ items: [], page: 1, page_size: 100, total: 0 })).toBe(true);
    expect(isRunPage({ items: [run()] })).toBe(false); // no total
    expect(isRunPage({ items: [{ run_id: "" }], total: 1 })).toBe(false);
    expect(isRunPage({ items: [{ id: "r1" }], total: 1 })).toBe(false);
    expect(isRunPage([run()])).toBe(false);
    expect(isRunPage(null)).toBe(false);
  });
});

describe("workStatusOfRun", () => {
  it.each<[string, WorkStatus]>([
    ["pending", "queued"], ["queued", "queued"], ["running", "running"],
    ["awaiting_approval", "waiting_approval"], ["awaiting_login", "waiting_login"],
    ["succeeded", "done"], ["success", "done"],
    ["failed", "failed"], ["partially_failed", "failed"], ["cancelled", "failed"], ["degraded", "failed"],
  ])("%s ⇒ %s", (status, expected) => {
    expect(workStatusOfRun(status)).toBe(expected);
  });

  it("an unknown or missing status is not guessed", () => {
    expect(workStatusOfRun("exploded")).toBeNull();
    expect(workStatusOfRun(null)).toBeNull();
    expect(workStatusOfRun(undefined)).toBeNull();
    expect(workStatusOfRun("")).toBeNull();
  });
});

describe("parseTime", () => {
  it("reads ISO 8601 with a zone", () => {
    expect(parseTime("2026-11-08T02:00:00Z")).toBe(Date.UTC(2026, 10, 8, 2));
    expect(parseTime("2026-11-08T09:00:00+07:00")).toBe(Date.UTC(2026, 10, 8, 2));
    expect(parseTime("2026-11-08T09:00:00.123456+07:00")).toBe(Date.UTC(2026, 10, 8, 2, 0, 0, 123));
    expect(parseTime("2026-11-08T09:00+0700")).toBe(Date.UTC(2026, 10, 8, 2));
  });

  it.each<[string, unknown]>([
    ["no zone (would be read as local time)", "2026-11-08T09:00:00"],
    ["a date only", "2026-11-08"],
    ["garbage", "yesterday"],
    ["an impossible date", "2026-13-45T09:00:00Z"],
    ["a number", 1_700_000_000_000],
    ["null", null],
  ])("%s ⇒ null", (_label, v) => {
    expect(parseTime(v)).toBeNull();
  });
});

describe("mapRun", () => {
  it("maps a run to a work item through its workflow's department", () => {
    expect(mapRun(run(), groups)).toEqual({
      id: "r1", groupId: "finance", workerIds: ["A", "B"], status: "running",
      createdAt: T0_MS, startedAt: T0_MS, finishedAt: null, waitingSince: null, workflowId: "wf_fin",
    });
  });

  it("created_at is the arrival time when present, else started_at (the platform stamps it at insert)", () => {
    expect(mapRun(run({ created_at: "2026-11-08T08:59:00+07:00" }), groups)?.createdAt).toBe(T0_MS - 60_000);
    expect(mapRun(run({ created_at: null }), groups)?.createdAt).toBe(T0_MS);
    const noTimes = mapRun(run({ started_at: null }), groups);
    expect(noTimes?.createdAt).toBeNull();
    expect(noTimes?.startedAt).toBeNull();
  });

  it("finishedAt only for a finished run", () => {
    const fin = "2026-11-08T09:30:00+07:00";
    expect(mapRun(run({ status: "succeeded", finished_at: fin }), groups)?.finishedAt).toBe(T0_MS + 1_800_000);
    expect(mapRun(run({ status: "failed", finished_at: fin }), groups)?.finishedAt).toBe(T0_MS + 1_800_000);
    expect(mapRun(run({ status: "running", finished_at: fin }), groups)?.finishedAt).toBeNull();
    expect(mapRun(run({ status: "succeeded", finished_at: null }), groups)?.finishedAt).toBeNull();
  });

  it("workflow_id null, unmatched, or shared across departments ⇒ department not known", () => {
    expect(mapRun(run({ workflow_id: null }), groups)).toMatchObject({ groupId: null, workerIds: [], workflowId: null });
    expect(mapRun(run({ workflow_id: "wf_unknown" }), groups)).toMatchObject({ groupId: null, workerIds: [] });
    expect(mapRun(run({ workflow_id: "wf_mixed" }), groups)).toMatchObject({ groupId: null, workerIds: ["C", "D"] });
  });

  it("an unknown status ⇒ no item", () => {
    expect(mapRun(run({ status: "exploded" }), groups)).toBeNull();
    expect(mapRun(run({ status: null }), groups)).toBeNull();
  });
});

/** A fake platform of `n` runs, newest first, one minute apart. */
function platform(n: number, opts: { failPage?: number; badPage?: number } = {}) {
  const all = Array.from({ length: n }, (_, i) => run({ run_id: `r${i}`, started_at: new Date(T0_MS - i * 60_000).toISOString() }));
  const paths: string[] = [];
  const getJson = vi.fn(async (path: string) => {
    paths.push(path);
    const q = new URLSearchParams(path.split("?")[1]);
    const page = Number(q.get("page"));
    const size = Number(q.get("page_size"));
    if (page === opts.failPage) throw new Error("network");
    if (page === opts.badPage) return { nope: true };
    return { items: all.slice((page - 1) * size, page * size), page, page_size: size, total: n };
  });
  return { all, getJson, paths };
}

describe("readRuns", () => {
  it("asks for 100 a page, newest first, and stops at the end of the list (history complete ⇒ historyFrom null)", async () => {
    const p = platform(250);
    const out = await readRuns(p.getJson, groups, T0_MS);
    expect(p.paths).toEqual(["/v2/runs?page=1&page_size=100", "/v2/runs?page=2&page_size=100", "/v2/runs?page=3&page_size=100"]);
    expect(out.items).toHaveLength(250);
    expect(out.historyFrom).toBeNull();
    expect(out.unknownStatuses).toEqual({});
  });

  it("a full last page that reaches the total stops without another request", async () => {
    const p = platform(200);
    await readRuns(p.getJson, groups, T0_MS);
    expect(p.paths).toHaveLength(2);
  });

  it("at most 10 pages; a longer history is cut at the oldest started_at read", async () => {
    const p = platform(RUNS_MAX_PAGES * RUNS_PAGE_SIZE + 5);
    const out = await readRuns(p.getJson, groups, T0_MS);
    expect(p.paths).toHaveLength(RUNS_MAX_PAGES);
    expect(out.items).toHaveLength(1_000);
    expect(out.historyFrom).toBe(T0_MS - 999 * 60_000);
  });

  it("the first page failing throws (the caller marks runs missing)", async () => {
    await expect(readRuns(platform(5, { failPage: 1 }).getJson, groups, T0_MS)).rejects.toThrow("network");
    await expect(readRuns(platform(5, { badPage: 1 }).getJson, groups, T0_MS)).rejects.toThrow("bad_payload");
  });

  it("a later page failing keeps what was read and cuts the history there", async () => {
    for (const opts of [{ failPage: 2 }, { badPage: 2 }]) {
      const out = await readRuns(platform(250, opts).getJson, groups, T0_MS);
      expect(out.items).toHaveLength(100);
      expect(out.historyFrom).toBe(T0_MS - 99 * 60_000);
    }
  });

  it("a cut history with no known start ⇒ historyFrom = now (nothing before it is known)", async () => {
    const getJson = vi.fn(async (path: string) => {
      const page = Number(new URLSearchParams(path.split("?")[1]).get("page"));
      if (page > 1) throw new Error("network");
      return { items: Array.from({ length: 100 }, (_, i) => run({ run_id: `x${i}`, started_at: null })), page, page_size: 100, total: 500 };
    });
    expect((await readRuns(getJson, groups, 42)).historyFrom).toBe(42);
  });

  it("counts unknown statuses instead of guessing, and drops a run seen twice across pages", async () => {
    const getJson = vi.fn(async () => ({
      items: [run({ run_id: "a" }), run({ run_id: "a" }), run({ run_id: "b", status: "exploded" }), run({ run_id: "c", status: null })],
      page: 1, page_size: 100, total: 4,
    }));
    const out = await readRuns(getJson, groups, T0_MS);
    expect(out.items.map((i) => i.id)).toEqual(["a"]);
    expect(out.unknownStatuses).toEqual({ exploded: 1, null: 1 });
  });
});
