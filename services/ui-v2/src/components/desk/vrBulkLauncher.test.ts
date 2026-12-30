import { beforeEach, describe, expect, it } from "vitest";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import {
  clampLauncherPosition,
  executeBulkTargets,
  filterBotsByPreset,
  loadLauncherPosition,
  saveLauncherPosition,
  summarizeBulkCounts,
} from "./vrBulkLauncher";

const sampleBots: BotBubble[] = [
  { id: "b1", name: "Coder A", kind: "chat", repo: "app", status: "working" },
  { id: "b2", name: "Shell B", kind: "terminal", repo: "infra", status: "blocked" },
  { id: "b3", name: "QA C", kind: "chat", repo: "app", status: "waiting" },
  { id: "b4", name: "Docs D", kind: "chat", repo: "docs", status: "idle" },
];

const sampleTasks: BotTask[] = [
  { taskId: "t1", title: "Build API", spec: "s", status: "failed", deps: [], result: null, runId: "r1" },
  { taskId: "t2", title: "Lint UI", spec: "s", status: "queued", deps: [], result: null, runId: "r1" },
  { taskId: "t3", title: "Ship Docs", spec: "s", status: "pending", deps: [], result: null, runId: "r1" },
  { taskId: "t4", title: "Deploy", spec: "s", status: "done", deps: [], result: null, runId: "r1" },
];

const sampleGates: PendingGate[] = [
  {
    gateId: "g1",
    runId: "r1",
    taskId: "t1",
    question: "Approve deploy?",
    options: ["approve", "reject"],
    createdAt: null,
    botId: "b1",
    botName: "Coder A",
  },
];

describe("vrBulkLauncher", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("filters bots cleanly across presets", () => {
    expect(filterBotsByPreset(sampleBots, "all").map((b) => b.id)).toEqual(["b1", "b2", "b3", "b4"]);
    expect(filterBotsByPreset(sampleBots, "working").map((b) => b.id)).toEqual(["b1"]);
    expect(filterBotsByPreset(sampleBots, "attention").map((b) => b.id)).toEqual(["b2", "b3"]);
    expect(filterBotsByPreset(sampleBots, "idle").map((b) => b.id)).toEqual(["b4"]);
    expect(filterBotsByPreset(sampleBots, "chat").map((b) => b.id)).toEqual(["b1", "b3", "b4"]);
  });

  it("summarizes actionable bulk counts accurately", () => {
    const counts = summarizeBulkCounts(sampleTasks, sampleGates, sampleBots);
    expect(counts.failedTasks.map((t) => t.taskId)).toEqual(["t1"]);
    expect(counts.queuedTasks.map((t) => t.taskId)).toEqual(["t2", "t3"]);
    expect(counts.pendingGates.length).toBe(1);
    expect(counts.actionableTotal).toBe(4);
    expect(counts.workingBots.length).toBe(1);
    expect(counts.attentionBots.length).toBe(2);
  });

  it("clamps floating launcher coordinates safely within the 3D viewport", () => {
    const clamped = clampLauncherPosition({ x: 9999, y: -50 }, 1200, 700, 400, 500);
    expect(clamped.x).toBe(1200 - 400 - 12);
    expect(clamped.y).toBe(52);
  });

  it("persists and isolates launcher position per user", () => {
    saveLauncherPosition("alice@example.com", { x: 120, y: 180 });
    expect(loadLauncherPosition("alice@example.com")).toEqual({ x: 120, y: 180 });
    expect(loadLauncherPosition("bob@example.com")).toBeNull();
    saveLauncherPosition("alice@example.com", null);
    expect(loadLauncherPosition("alice@example.com")).toBeNull();
  });

  it("executes bulk workers concurrently and tracks partial failures", async () => {
    const summary = await executeBulkTargets(
      "Bulk test",
      ["ok-1", "bad-2", "ok-3"],
      (id) => ({ id, label: id }),
      async (id) => {
        if (id === "bad-2") throw new Error("boom");
      },
    );
    expect(summary.total).toBe(3);
    expect(summary.succeeded).toBe(2);
    expect(summary.failed).toBe(1);
    expect(summary.items.find((i) => i.id === "bad-2")?.error).toBe("boom");
  });
});
