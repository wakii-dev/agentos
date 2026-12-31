import { describe, expect, it } from "vitest";
import type { BotBubble, PendingGate } from "@/lib/companyTypes";
import type { BaDevMessage } from "./vrBaDevSync";
import {
  sanitizeCustomWidgetsForSync,
  sanitizeHomeConfigForSync,
  sanitizePanelsForSync,
} from "./vrDeskWorkspaceSync";
import {
  closeTaskChatPanel,
  computeDynamicChatGridSlots,
  DEFAULT_HOME_DESKTOP_CONFIG,
  minimizeTaskChatPanel,
  moveHomeWidget,
  openTaskChatPanel,
  partitionTaskChatPanels,
  pickSessionForTaskPanel,
  pinHomeBuiltInWidget,
  pinHomeCustomWidget,
  removeHomeWidget,
  reorderHomeWidget,
  resizeHomeWidget,
  resolvePanelGateSuggestion,
  restoreTaskChatPanel,
  sanitizeHomeDesktopConfig,
  sanitizeTaskChatPanels,
  type TaskChatPanelItem,
} from "./vrTaskChatGrid";

describe("vrTaskChatGrid dynamic 1–6 layout", () => {
  it("computes exact row/column spans matching user spec for 1..6 chats", () => {
    expect(computeDynamicChatGridSlots(0)).toEqual({ rows: 1, colSpans: [], label: "0/6" });
    expect(computeDynamicChatGridSlots(1)).toEqual({ rows: 1, colSpans: [6], label: "1/6 · Full" });
    expect(computeDynamicChatGridSlots(2)).toEqual({ rows: 1, colSpans: [3, 3], label: "2/6 · 50/50" });
    expect(computeDynamicChatGridSlots(3)).toEqual({ rows: 1, colSpans: [2, 2, 2], label: "3/6 · 3 cột" });
    expect(computeDynamicChatGridSlots(4)).toEqual({ rows: 2, colSpans: [2, 2, 2, 6], label: "4/6 · 3+1" });
    expect(computeDynamicChatGridSlots(5)).toEqual({ rows: 2, colSpans: [2, 2, 2, 3, 3], label: "5/6 · 3+2" });
    expect(computeDynamicChatGridSlots(6)).toEqual({ rows: 2, colSpans: [2, 2, 2, 2, 2, 2], label: "6/6 · 3+3" });
  });

  it("auto-minimizes the oldest visible chat into Messenger dock when opening a 7th", () => {
    let panels: TaskChatPanelItem[] = [];
    for (let i = 1; i <= 7; i += 1) {
      panels = openTaskChatPanel(
        panels,
        { id: `t_${i}`, source: "firebase", title: `Task ${i}` },
        i * 100,
      );
    }
    const { visible, minimized, placement } = partitionTaskChatPanels(panels);
    expect(visible).toHaveLength(6);
    expect(minimized.map((m) => m.id)).toEqual(["t_1"]);
    expect(placement.label).toBe("6/6 · 3+3");
  });

  it("reflows remaining chats when minimizing and restores cleanly", () => {
    let panels: TaskChatPanelItem[] = [];
    for (let i = 1; i <= 4; i += 1) {
      panels = openTaskChatPanel(panels, { id: `t_${i}`, source: "jira", title: `Jira ${i}` }, i * 10);
    }
    expect(partitionTaskChatPanels(panels).placement.label).toBe("4/6 · 3+1");

    panels = minimizeTaskChatPanel(panels, "t_2");
    expect(partitionTaskChatPanels(panels).placement.label).toBe("3/6 · 3 cột");
    expect(partitionTaskChatPanels(panels).minimized.map((p) => p.id)).toEqual(["t_2"]);

    panels = restoreTaskChatPanel(panels, "t_2", 999);
    expect(partitionTaskChatPanels(panels).placement.label).toBe("4/6 · 3+1");

    panels = closeTaskChatPanel(panels, "t_1");
    expect(panels).toHaveLength(3);
  });

  it("pins, resizes, moves, drag-reorders, sanitizes, and removes macOS Home widgets", () => {
    let cfg = DEFAULT_HOME_DESKTOP_CONFIG;
    cfg = pinHomeBuiltInWidget(cfg, "sessions");
    expect(cfg.widgets.some((w) => w.builtInId === "sessions")).toBe(true);

    cfg = pinHomeCustomWidget(cfg, "c_kpi_1", "M");
    expect(cfg.widgets.some((w) => w.customDefId === "c_kpi_1" && w.size === "M")).toBe(true);

    cfg = resizeHomeWidget(cfg, "hw_custom_c_kpi_1", "L");
    expect(cfg.widgets.find((w) => w.customDefId === "c_kpi_1")?.size).toBe("L");

    const prevIndex = cfg.widgets.findIndex((w) => w.customDefId === "c_kpi_1");
    cfg = moveHomeWidget(cfg, "hw_custom_c_kpi_1", -1);
    expect(cfg.widgets.findIndex((w) => w.customDefId === "c_kpi_1")).toBe(prevIndex - 1);

    cfg = reorderHomeWidget(cfg, "hw_custom_c_kpi_1", "hw_jira");
    expect(cfg.widgets[0].id).toBe("hw_custom_c_kpi_1");
    expect(reorderHomeWidget(cfg, "hw_jira", "hw_jira")).toBe(cfg);

    const sanitized = sanitizeHomeDesktopConfig({
      wallpaper: "midnight",
      widgets: [
        { id: "hw_jira", kind: "builtin", builtInId: "jira", size: "L" },
        { id: "bad", kind: "builtin", builtInId: "nonexistent", size: "S" },
      ],
    });
    expect(sanitized.wallpaper).toBe("midnight");
    expect(sanitized.widgets).toEqual([{ id: "hw_jira", kind: "builtin", builtInId: "jira", size: "L" }]);

    cfg = removeHomeWidget(cfg, "hw_custom_c_kpi_1");
    expect(cfg.widgets.some((w) => w.customDefId === "c_kpi_1")).toBe(false);
    expect(DEFAULT_HOME_DESKTOP_CONFIG.widgets.some((w) => w.builtInId === "priority_queue")).toBe(true);
  });

  it("sanitizes synced task chat panels safely", () => {
    const cleaned = sanitizeTaskChatPanels([
      {
        id: "jira_PAY-1",
        source: "jira",
        title: "Thanh toán QR",
        jiraKey: "PAY-1",
        openBlockers: 2,
        minimized: false,
        lastActiveAt: 1234,
      },
      { bad: true },
    ]);
    expect(cleaned).toHaveLength(1);
    expect(cleaned[0]).toMatchObject({
      id: "jira_PAY-1",
      source: "jira",
      jiraKey: "PAY-1",
      openBlockers: 2,
      minimized: false,
    });
  });

  it("picks an unclaimed session on the selected bot for each task panel", () => {
    const bot: BotBubble = {
      id: "bot-1",
      name: "Claude Dev",
      kind: "chat",
      repo: "agentos",
      status: "working",
      sessions: [
        { sessionId: "sess-a", status: "working", repo: "agentos" },
        { sessionId: "sess-b", status: "idle", repo: "agentos" },
      ],
    };
    const panels: TaskChatPanelItem[] = [
      { id: "t1", source: "jira", title: "Task 1", botId: "bot-1", sessionId: "sess-a", minimized: false, lastActiveAt: 1 },
      { id: "t2", source: "jira", title: "Task 2", botId: "bot-1", minimized: false, lastActiveAt: 2 },
    ];
    expect(pickSessionForTaskPanel(bot, panels, "t1")).toBe("sess-a");
    expect(pickSessionForTaskPanel(bot, panels, "t2")).toBe("sess-b");
  });

  it("derives a suggested Gate resolution from a BA-resolved question in Team chat", () => {
    const gate: PendingGate = {
      gateId: "gate-9",
      runId: "run-1",
      taskId: "task-1",
      question: "Dùng webhook v1 hay v2?",
      options: ["approve", "reject"],
      createdAt: null,
      botId: "bot-1",
      botName: "Claude Dev",
    };
    const messages: BaDevMessage[] = [
      {
        id: "qst_1",
        threadId: "th_1",
        senderUid: "u1",
        senderName: "Dev",
        senderRole: "dev",
        kind: "question",
        body: "Gate gate-9 đang chờ chốt với BA:\nDùng webhook v1 hay v2?",
        severity: "blocker",
        optionA: "approve",
        optionB: "reject",
        resolutionStatus: "resolved",
        selectedOption: "B",
        decisionNote: "Chưa đủ quota nên tạm từ chối v2",
        resolvedByUid: "u2",
        resolvedByName: "Lan BA",
      },
    ];
    const suggestion = resolvePanelGateSuggestion(gate, messages, "qst_1");
    expect(suggestion).toEqual({
      gateId: "gate-9",
      messageId: "qst_1",
      resolution: "reject",
      note: "[BA Lan BA]: Chưa đủ quota nên tạm từ chối v2",
      decidedBy: "Lan BA",
      decisionSummary: "reject — Chưa đủ quota nên tạm từ chối v2",
    });
  });

  it("sanitizes Home config, custom widgets, and panels safely for Firestore sync", () => {
    const home = sanitizeHomeConfigForSync({
      wallpaper: "sequoia",
      widgets: [{ id: "hw_jira", kind: "builtin", builtInId: "jira", size: "L" }],
    });
    expect(home.wallpaper).toBe("sequoia");
    expect(home.widgets).toHaveLength(1);

    const custom = sanitizeCustomWidgetsForSync([
      {
        id: "cw_1",
        kind: "embed_frame",
        title: "Board",
        embedUrl: "javascript:alert(1)",
      },
    ]);
    expect(custom).toHaveLength(1);
    expect(custom[0].embedUrl).toBeUndefined();

    const panels = sanitizePanelsForSync([
      {
        id: "p_1",
        source: "jira",
        title: "PAY-10",
        botId: "bot-1",
        sessionId: "sess-b",
        linkedGateId: "gate-9",
        minimized: false,
        lastActiveAt: 100,
      },
    ]);
    expect(panels[0].sessionId).toBe("sess-b");
    expect(panels[0].linkedGateId).toBe("gate-9");
  });
});

