import { describe, expect, it } from "vitest";
import type { BotBubble, PendingGate } from "@/lib/companyTypes";
import type { BaDevMessage } from "./vrBaDevSync";
import {
  AUTO_BACKUP_THROTTLE_MS,
  buildBackupHash,
  hasMeaningfulDeskData,
  mergeRemoteDeskWorkspace,
  parseRemoteDeskWorkspace,
  PRESET_BACKUP_THROTTLE_MS,
  restoreDeskBackupToLocal,
  sanitizeBotDomainOverridesForSync,
  sanitizeCustomWidgetsForSync,
  sanitizeHomeConfigForSync,
  sanitizeNotesForSync,
  sanitizePanelsForSync,
  sanitizePresetsForSync,
  sanitizeQuickPromptsForSync,
  sanitizeStringListForSync,
  sanitizeTodosForSync,
  sanitizeUserPrefsForSync,
  shouldAutoBackup,
  type SyncedDeskWorkspacePayload,
} from "./vrDeskWorkspaceSync";
import { loadBotDomainOverrides, saveBotDomainOverrides } from "@/lib/taskAutoAssign";
import {
  buildDailyStandupMarkdown,
  loadDeskNotes,
  loadDeskTodos,
  sanitizeCommandSnippets,
  sanitizeStandupNotes,
  saveDeskNotes,
  saveDeskTodos,
} from "./vrDeskTools";
import {
  closeTaskChatPanel,
  computeDynamicChatGridSlots,
  DEFAULT_HOME_DESKTOP_CONFIG,
  minimizeTaskChatPanel,
  moveHomeWidget,
  openTaskChatPanel,
  overwriteTaskChatPreset,
  partitionTaskChatPanels,
  pickSessionForTaskPanel,
  pinHomeBuiltInWidget,
  pinHomeCustomWidget,
  removeHomeWidget,
  renameTaskChatPreset,
  reorderHomeWidget,
  resizeHomeWidget,
  resolvePanelGateSuggestion,
  restoreTaskChatPanel,
  sanitizeHomeDesktopConfig,
  sanitizeTaskChatPanels,
  setDefaultTaskChatPreset,
  updateTaskPanelContext,
  type TaskChatPanelItem,
  type TaskChatPreset,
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
    expect(cfg.widgets.findIndex((w) => w.id === "hw_custom_c_kpi_1")).toBe(
      cfg.widgets.findIndex((w) => w.id === "hw_jira") - 1,
    );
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

    const presets = sanitizePresetsForSync([
      {
        id: "preset_1",
        name: "Ca sáng",
        panels: [{ id: "p_1", source: "jira", title: "PAY-10", minimized: false, lastActiveAt: 100 }],
        updatedAt: "2026-12-30T00:00:00.000Z",
      },
      { id: "", name: "Invalid" },
    ]);
    expect(presets).toHaveLength(1);
    expect(presets[0].name).toBe("Ca sáng");
    expect(presets[0].panels).toHaveLength(1);

    const userPrefs = sanitizeUserPrefsForSync({
      displayName: "  Dev Lead  ",
      gateWarnMin: 12,
      gateSlaMin: 45,
      breakIntervalMin: 60,
      focusSound: "rain",
      focusVolume: 0.5,
      chimeEnabled: true,
    });
    expect(userPrefs.displayName).toBe("Dev Lead");
    expect(userPrefs.focusSound).toBe("rain");
    expect(userPrefs.focusVolume).toBe(0.5);

    const todos = sanitizeTodosForSync([
      { id: "td_1", text: "Fix Gate SLA bug", done: true },
      { id: "", text: "Invalid" },
    ]);
    expect(todos).toHaveLength(1);
    expect(todos[0].text).toBe("Fix Gate SLA bug");
    expect(todos[0].done).toBe(true);

    const notes = sanitizeNotesForSync("## Ghi chú hôm nay\n- Triển khai Firestore sync");
    expect(notes).toContain("Ghi chú hôm nay");

    const prompts = sanitizeQuickPromptsForSync([
      { id: "qp_1", label: "Review PR", prompt: "Kiểm tra PR {branch}", category: "Chất lượng" },
    ]);
    expect(prompts).toHaveLength(1);
    expect(prompts[0].category).toBe("Chất lượng");

    const pinnedBots = sanitizeStringListForSync(["bot-1", "bot-2", "bot-1"]);
    expect(pinnedBots).toEqual(["bot-1", "bot-2"]);
  });

  it("preserves local optional fields when merging a legacy Firestore doc and overwrites when present", () => {
    const local: SyncedDeskWorkspacePayload = {
      homeConfig: { wallpaper: "sonoma", widgets: [] },
      customWidgets: [],
      panels: [],
      taskChatPresets: [{ id: "pr_local", name: "Local Preset", panels: [], updatedAt: "2026-12-30T00:00:00.000Z" }],
      userPrefs: {
        displayName: "Local Dev",
        gateWarnMin: 15,
        gateSlaMin: 60,
        breakIntervalMin: 50,
        focusSound: "rain",
        focusVolume: 0.4,
        chimeEnabled: false,
      },
      todos: [{ id: "td_local", text: "Keep me", done: false }],
      notes: "Local markdown note",
      quickPrompts: [{ id: "qp_local", label: "Fix bug", prompt: "Fix {id}", category: "Dev" }],
      pinnedBotIds: ["bot-local"],
      pinnedRepos: ["org/local-repo"],
      botDomainOverrides: { "bot-local": ["frontend", "qa"] },
    };

    const legacyParsed = parseRemoteDeskWorkspace({
      homeConfig: { wallpaper: "sequoia", widgets: [] },
      customWidgets: [],
      panels: [],
    });
    expect(legacyParsed.meta).toEqual({
      hasTaskChatPresets: false,
      hasUserPrefs: false,
      hasTodos: false,
      hasNotes: false,
      hasCommandSnippets: false,
      hasStandupNotes: false,
      hasQuickPrompts: false,
      hasPinnedBotIds: false,
      hasPinnedRepos: false,
      hasDeskScope: false,
      hasBotDomainOverrides: false,
    });

    const mergedLegacy = mergeRemoteDeskWorkspace(local, legacyParsed.payload, legacyParsed.meta);
    expect(mergedLegacy.homeConfig.wallpaper).toBe("sequoia");
    expect(mergedLegacy.taskChatPresets).toEqual(local.taskChatPresets);
    expect(mergedLegacy.userPrefs).toEqual(local.userPrefs);
    expect(mergedLegacy.todos).toEqual(local.todos);
    expect(mergedLegacy.notes).toBe("Local markdown note");
    expect(mergedLegacy.quickPrompts).toEqual(local.quickPrompts);
    expect(mergedLegacy.pinnedBotIds).toEqual(["bot-local"]);
    expect(mergedLegacy.pinnedRepos).toEqual(["org/local-repo"]);
    expect(mergedLegacy.botDomainOverrides).toEqual({ "bot-local": ["frontend", "qa"] });

    const explicitParsed = parseRemoteDeskWorkspace({
      homeConfig: { wallpaper: "sequoia", widgets: [] },
      customWidgets: [],
      panels: [],
      todos: [],
      notes: "",
      pinnedBotIds: [],
      deskScope: "all",
      botDomainOverrides: { "bot-remote": ["backend", "invalid-domain"] },
    });
    expect(explicitParsed.meta.hasBotDomainOverrides).toBe(true);
    const mergedExplicit = mergeRemoteDeskWorkspace(local, explicitParsed.payload, explicitParsed.meta);
    expect(mergedExplicit.todos).toEqual([]);
    expect(mergedExplicit.notes).toBe("");
    expect(mergedExplicit.pinnedBotIds).toEqual([]);
    expect(mergedExplicit.pinnedRepos).toEqual(["org/local-repo"]);
    expect(mergedExplicit.userPrefs).toEqual(local.userPrefs);
    expect(mergedExplicit.deskScope).toBe("all");
    expect(mergedExplicit.botDomainOverrides).toEqual({ "bot-remote": ["backend"] });
  });

  it("throttles and deduplicates auto-backups and restores presets-only vs full Desk OS state", () => {
    const empty: SyncedDeskWorkspacePayload = {
      homeConfig: DEFAULT_HOME_DESKTOP_CONFIG,
      customWidgets: [],
      panels: [],
      taskChatPresets: [],
      userPrefs: {
        displayName: "",
        gateWarnMin: 15,
        gateSlaMin: 30,
        breakIntervalMin: 50,
        focusSound: "off",
        focusVolume: 0.3,
        chimeEnabled: true,
      },
      todos: [],
      notes: "",
      quickPrompts: [],
      pinnedBotIds: [],
      pinnedRepos: [],
      deskScope: "personal",
    };
    expect(hasMeaningfulDeskData(empty)).toBe(false);
    expect(
      shouldAutoBackup({
        payload: empty,
        reason: "auto",
        lastHash: "",
        lastBackupAtMs: 0,
        nowMs: 1_000_000,
      }),
    ).toBe(false);

    const populated: SyncedDeskWorkspacePayload = {
      ...empty,
      taskChatPresets: [
        {
          id: "pr_1",
          name: "Shift Morning",
          panels: [{ id: "p1", source: "jira", title: "PAY-1", minimized: false, lastActiveAt: 10 }],
          updatedAt: "2026-12-31T00:00:00.000Z",
        },
      ],
      notes: "Cloud backup note",
      todos: [{ id: "td_1", text: "Verify restore", done: false }],
      deskScope: "all",
    };
    expect(hasMeaningfulDeskData(populated)).toBe(true);
    const hash = buildBackupHash(populated);

    // Dedup skips identical hash
    expect(
      shouldAutoBackup({
        payload: populated,
        reason: "preset",
        lastHash: hash,
        lastBackupAtMs: 0,
        nowMs: 1_000_000,
      }),
    ).toBe(false);

    // Preset trigger uses shorter throttle than auto
    expect(
      shouldAutoBackup({
        payload: populated,
        reason: "auto",
        lastHash: "h_old",
        lastBackupAtMs: 1_000_000,
        nowMs: 1_000_000 + PRESET_BACKUP_THROTTLE_MS + 100,
      }),
    ).toBe(false);
    expect(
      shouldAutoBackup({
        payload: populated,
        reason: "preset",
        lastHash: "h_old",
        lastBackupAtMs: 1_000_000,
        nowMs: 1_000_000 + PRESET_BACKUP_THROTTLE_MS + 100,
      }),
    ).toBe(true);
    expect(
      shouldAutoBackup({
        payload: populated,
        reason: "auto",
        lastHash: "h_old",
        lastBackupAtMs: 1_000_000,
        nowMs: 1_000_000 + AUTO_BACKUP_THROTTLE_MS + 100,
      }),
    ).toBe(true);

    // Presets-only restore keeps existing local notes, todos, and botDomainOverrides intact
    const testUser = "cloud-restore-test@example.com";
    saveDeskNotes(testUser, "Keep my local note");
    saveDeskTodos(testUser, [{ id: "td_keep", text: "Keep todo", done: true }]);
    saveBotDomainOverrides({ "bot-keep": ["security"] });
    const restoredWithDomains: SyncedDeskWorkspacePayload = {
      ...populated,
      botDomainOverrides: { "bot-cloud": ["devops", "database"] },
    };
    expect(sanitizeBotDomainOverridesForSync({ "bot-x": ["frontend", "unknown", "frontend"] })).toEqual({
      "bot-x": ["frontend"],
    });
    restoreDeskBackupToLocal(testUser, restoredWithDomains, "presets");
    expect(loadDeskNotes(testUser)).toBe("Keep my local note");
    expect(loadDeskTodos(testUser)).toEqual([{ id: "td_keep", text: "Keep todo", done: true }]);
    expect(loadBotDomainOverrides()).toEqual({ "bot-keep": ["security"] });

    // Full restore replaces notes, todos, and botDomainOverrides too
    restoreDeskBackupToLocal(testUser, restoredWithDomains, "full");
    expect(loadDeskNotes(testUser)).toBe("Cloud backup note");
    expect(loadDeskTodos(testUser)).toEqual([{ id: "td_1", text: "Verify restore", done: false }]);
    expect(loadBotDomainOverrides()).toEqual({ "bot-cloud": ["devops", "database"] });
  });

  it("renames, overwrites, sets startup default preset, and enforces a single default on sync", () => {
    const initial: TaskChatPreset[] = [
      {
        id: "pr_a",
        name: "Ca sáng",
        panels: [{ id: "p1", source: "jira", title: "PAY-1", minimized: false, lastActiveAt: 10 }],
        updatedAt: "2026-12-30T00:00:00.000Z",
      },
      {
        id: "pr_b",
        name: "Review PR",
        panels: [{ id: "p2", source: "firebase", title: "PR #12", minimized: false, lastActiveAt: 20 }],
        updatedAt: "2026-12-30T00:00:00.000Z",
        isDefault: true,
      },
    ];

    const renamed = renameTaskChatPreset(initial, "pr_a", "  Ca chiều  ", "2026-12-31T01:00:00.000Z");
    expect(renamed[0].name).toBe("Ca chiều");
    expect(renamed[0].updatedAt).toBe("2026-12-31T01:00:00.000Z");

    const updatedPanels: TaskChatPanelItem[] = [
      { id: "p9", source: "jira", title: "PAY-9", minimized: true, lastActiveAt: 50 },
    ];
    const overwritten = overwriteTaskChatPreset(renamed, "pr_a", updatedPanels, "2026-12-31T02:00:00.000Z");
    expect(overwritten[0].panels).toHaveLength(1);
    expect(overwritten[0].panels[0].id).toBe("p9");
    expect(overwritten[0].panels[0].minimized).toBe(false);

    const defaulted = setDefaultTaskChatPreset(overwritten, "pr_a");
    expect(defaulted[0].isDefault).toBe(true);
    expect(defaulted[1].isDefault).toBeUndefined();

    const cleared = setDefaultTaskChatPreset(defaulted, null);
    expect(cleared.every((p) => !p.isDefault)).toBe(true);

    // Sync sanitizer keeps only the first isDefault: true
    const synced = sanitizePresetsForSync([
      { ...initial[0], isDefault: true },
      { ...initial[1], isDefault: true },
    ]);
    expect(synced[0].isDefault).toBe(true);
    expect(synced[1].isDefault).toBeUndefined();
  });

  it("updates panel context safely and sanitizes command snippets, standup notes, and markdown export", () => {
    const panels: TaskChatPanelItem[] = [
      { id: "p1", source: "ai", title: "Fix retry", minimized: false, lastActiveAt: 10 },
    ];
    const updated = updateTaskPanelContext(panels, "p1", {
      panelTab: "context",
      repo: "services/ui-v2",
      branch: "feat/desk-wave1",
      prUrl: "javascript:alert(1)",
      taskType: "bugfix",
      scratchpad: "Check webhook retries",
    });
    expect(updated[0].panelTab).toBe("context");
    expect(updated[0].repo).toBe("services/ui-v2");
    expect(updated[0].branch).toBe("feat/desk-wave1");
    expect(updated[0].prUrl).toBeUndefined();
    expect(updated[0].taskType).toBe("bugfix");
    expect(updated[0].scratchpad).toBe("Check webhook retries");

    const validPr = updateTaskPanelContext(updated, "p1", {
      prUrl: "https://github.com/org/repo/pull/42",
    });
    expect(validPr[0].prUrl).toBe("https://github.com/org/repo/pull/42");

    const snippets = sanitizeCommandSnippets([
      { id: "s1", label: "Run unit tests", group: "test", command: "npm test" },
      { id: "bad", label: "", group: "invalid", command: "" },
    ]);
    expect(snippets).toEqual([
      { id: "s1", label: "Run unit tests", group: "test", command: "npm test" },
    ]);

    const note = sanitizeStandupNotes({ dateKey: "2026-12-31", text: "Demo at 10am" });
    expect(note).toEqual({ dateKey: "2026-12-31", text: "Demo at 10am" });

    const md = buildDailyStandupMarkdown({
      dateKey: "2026-12-31",
      userName: "An",
      companyTasks: [
        { taskId: "t1", title: "Ship diff tab", spec: "", status: "done", deps: [], result: null, runId: "r1" },
        { taskId: "t2", title: "Fix login", spec: "", status: "running", deps: [], result: null, runId: "r1" },
        { taskId: "t3", title: "Deploy staging", spec: "", status: "failed", deps: [], result: null, runId: "r1" },
      ],
      gates: [],
      commits: [
        {
          hash: "abcdef1234567890",
          shortHash: "abcdef1",
          author: "Dev",
          authorInitials: "DV",
          timestamp: "2026-12-31T08:00:00Z",
          relativeTime: "10m ago",
          refs: [],
          subject: "feat: wave 1 triage",
          filesChanged: 2,
          insertions: 10,
          deletions: 3,
        },
      ],
      standupNote: "Ready for review",
    });
    expect(md).toContain("2026-12-31");
    expect(md).toContain("Ship diff tab");
    expect(md).toContain("abcdef1");
    expect(md).toContain("Fix login");
    expect(md).toContain("Deploy staging");
    expect(md).toContain("Ready for review");
  });
});

