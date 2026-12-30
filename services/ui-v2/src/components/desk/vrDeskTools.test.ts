import { beforeEach, describe, expect, it } from "vitest";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { TicketBoardRow } from "@/lib/session";
import {
  buildPriorityQueue,
  buildShiftBriefingText,
  clampWindowLayout,
  createDefaultWindowLayout,
  DEFAULT_USER_PREFS,
  expandQuickPrompt,
  formatCountdown,
  formatElapsedCompact,
  getAutoEnvironmentByHour,
  loadDeskNotes,
  loadDeskTodos,
  loadQuickPrompts,
  loadUserPreferences,
  saveDeskNotes,
  saveDeskTodos,
  saveQuickPrompts,
  saveUserPreferences,
  snapToGrid,
} from "./vrDeskTools";

describe("vrDeskTools", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("snaps coordinates accurately to 16px grid when enabled", () => {
    expect(snapToGrid(23, true)).toBe(16);
    expect(snapToGrid(25, true)).toBe(32);
    expect(snapToGrid(23.4, false)).toBe(23);
  });

  it("creates valid default window layout and clamps windows on narrow viewports", () => {
    const layout = createDefaultWindowLayout(1440, 760);
    expect(layout.left.x).toBeGreaterThanOrEqual(0);
    expect(layout.center.x).toBeGreaterThan(layout.left.x);
    expect(layout.right.x + layout.right.width).toBeLessThanOrEqual(1440);

    const offscreen = {
      left: { x: 980, y: 600, width: 520, height: 640, z: 1 },
      center: { x: 500, y: 40, width: 700, height: 500, z: 2 },
      right: { x: -40, y: -20, width: 320, height: 420, z: 1 },
    };
    const clamped = clampWindowLayout(offscreen, 900, 600);
    expect(clamped.left.x + clamped.left.width).toBeLessThanOrEqual(900);
    expect(clamped.right.x).toBe(0);
    expect(clamped.right.y).toBe(0);
    expect(clamped.center.width).toBeLessThanOrEqual(900);
  });

  it("expands dynamic variables in quick prompt templates", () => {
    const out = expandQuickPrompt("Kiểm tra {bot} cho {task} bởi {user} ({date} {time})", {
      botName: "PlannerBot",
      taskTitle: "Triển khai API",
      userName: "Minh",
    });
    expect(out).toContain("PlannerBot");
    expect(out).toContain("Triển khai API");
    expect(out).toContain("Minh");
    expect(out).toMatch(/\d{2}\/\d{2}\/\d{4}/);
    expect(out).toMatch(/\d{2}:\d{2}/);
  });

  it("isolates persisted personalization per user email", () => {
    saveDeskNotes("alice@company.test", "Ghi chú riêng của Alice");
    saveDeskNotes("bob@company.test", "Ghi chú riêng của Bob");
    expect(loadDeskNotes("alice@company.test")).toBe("Ghi chú riêng của Alice");
    expect(loadDeskNotes("bob@company.test")).toBe("Ghi chú riêng của Bob");

    saveDeskTodos("alice@company.test", [{ id: "1", text: "Duyệt PR", done: false }]);
    expect(loadDeskTodos("alice@company.test")).toHaveLength(1);
    expect(loadDeskTodos("bob@company.test")).toHaveLength(0);

    saveQuickPrompts("alice@company.test", [{ id: "p1", label: "Check", category: "Chung", prompt: "Ping {bot}" }]);
    expect(loadQuickPrompts("alice@company.test")[0].label).toBe("Check");
    expect(loadQuickPrompts("bob@company.test").length).toBeGreaterThan(1);

    saveUserPreferences("alice@company.test", { ...DEFAULT_USER_PREFS, displayName: "Alice", gateSlaMin: 20 });
    expect(loadUserPreferences("alice@company.test").displayName).toBe("Alice");
    expect(loadUserPreferences("alice@company.test").gateSlaMin).toBe(20);
    expect(loadUserPreferences("bob@company.test").gateSlaMin).toBe(DEFAULT_USER_PREFS.gateSlaMin);
  });

  it("orders priority alert queue by severity and SLA age", () => {
    const now = Date.parse("2026-12-29T12:00:00Z");
    const gates: PendingGate[] = [
      {
        gateId: "g-normal",
        runId: "r1",
        taskId: "t1",
        question: "Xác nhận deploy dev",
        options: ["approve", "reject"],
        createdAt: "2026-12-29T11:55:00Z",
        botId: "b1",
        botName: "DevBot",
        priority: "normal",
      },
      {
        gateId: "g-overdue",
        runId: "r2",
        taskId: "t2",
        question: "Duyệt hotfix prod",
        options: ["approve", "reject"],
        createdAt: "2026-12-29T11:10:00Z",
        botId: "b2",
        botName: "OpsBot",
        priority: "high",
      },
    ];
    const failedTasks: BotTask[] = [
      {
        taskId: "tk-fail",
        title: "Build CI failed",
        spec: "",
        status: "failed",
        deps: [],
        result: null,
        runId: "r1",
      },
    ];
    const blockedBots: BotBubble[] = [
      {
        id: "b-block",
        name: "QABot",
        kind: "claude",
        repo: "agentos",
        status: "blocked",
        sessions: [],
        taskCounts: { active: 0, queued: 0, failed: 1, done: 0 },
      } as unknown as BotBubble,
    ];
    const tickets: TicketBoardRow[] = [
      {
        id: "tkt-1",
        orgId: "org-1",
        route: "support",
        title: "Sự cố đăng nhập",
        status: "open",
        boardStatus: "escalated",
        currentPhase: "triage",
        pendingGatesCount: 0,
        raiStatus: "none",
        escalated: true,
        createdBy: "ops@company.test",
        createdAt: "2026-12-29T11:20:00Z",
        updatedAtMs: now - 25 * 60000,
      },
    ];

    const queue = buildPriorityQueue({
      gates,
      failedTasks,
      blockedBots,
      findings: [],
      tickets,
      nowMs: now,
      warnMin: 15,
      slaMin: 30,
    });

    expect(queue[0].id).toBe("gate-g-overdue");
    expect(queue[0].severity).toBe("urgent");
    expect(queue[0].slaRemainingMin).toBe(-20);
    expect(queue[queue.length - 1].id).toBe("gate-g-normal");
  });

  it("builds start-of-shift and end-of-day briefings from real workspace state", () => {
    const startText = buildShiftBriefingText({
      mode: "start",
      userName: "Minh",
      bots: [],
      gates: [],
      companyTasks: [],
      tickets: [],
      todos: [{ id: "1", text: "Kiểm tra pipeline", done: false }],
      notes: "Nhớ báo team QA",
    });
    expect(startText).toContain("Tóm tắt đầu ca");
    expect(startText).toContain("Minh");
    expect(startText).toContain("Kiểm tra pipeline");

    const endText = buildShiftBriefingText({
      mode: "end",
      userName: "Minh",
      bots: [],
      gates: [],
      companyTasks: [],
      tickets: [],
      todos: [{ id: "1", text: "Đã chốt release", done: true }],
      notes: "Hoàn thành đúng hạn",
    });
    expect(endText).toContain("Báo cáo cuối ngày");
    expect(endText).toContain("Đã chốt release");
    expect(endText).toContain("Hoàn thành đúng hạn");
  });

  it("formats countdowns, elapsed durations, and time-of-day environments", () => {
    expect(formatCountdown(125)).toBe("02:05");
    expect(formatElapsedCompact(0)).toBe("<1p");
    expect(formatElapsedCompact(42)).toBe("42p");
    expect(formatElapsedCompact(125)).toBe("2g5p");
    expect(getAutoEnvironmentByHour(9)).toBe("mountain");
    expect(getAutoEnvironmentByHour(20)).toBe("studio");
    expect(getAutoEnvironmentByHour(2)).toBe("obsidian");
  });
});
