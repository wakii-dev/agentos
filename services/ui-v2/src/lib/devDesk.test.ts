import { describe, expect, it } from "vitest";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import {
  DEFAULT_DESK_STATE,
  MAX_DESK_PANELS,
  applyLayoutPreset,
  clampSplitRatio,
  closeDeskPanel,
  defaultSplitRatioForMode,
  deleteLayoutPreset,
  isRiskyTerminalCommand,
  jumpToDeskPanel,
  loadDeskState,
  matchesPersonalScope,
  normalizeDeskTaskBucket,
  pickBestSessionForTask,
  saveDeskState,
  saveLayoutPreset,
  swapDeskPanels,
  toggleDefaultLayoutPreset,
  toggleDeskPin,
  type DeskState,
} from "@/lib/devDesk";

describe("devDesk helpers", () => {
  it("opens, deduplicates, and expands layout mode via jumpToDeskPanel", () => {
    let state: DeskState = { ...DEFAULT_DESK_STATE, panels: [] };
    const r1 = jumpToDeskPanel(state, { botId: "bot-a", sessionId: "s-a1" });
    expect(r1.reused).toBe(false);
    expect(r1.state.panels).toHaveLength(1);
    state = r1.state;

    // Dedupe same bot + session
    const rDup = jumpToDeskPanel(state, { botId: "bot-a", sessionId: "s-a1", focusTaskId: "t-9" });
    expect(rDup.reused).toBe(true);
    expect(rDup.state.panels).toHaveLength(1);
    expect(rDup.state.panels[0].focusTaskId).toBe("t-9");

    // Open second panel in parallel
    const r2 = jumpToDeskPanel(state, { botId: "bot-b", sessionId: "s-b1" }, { openInNew: true });
    expect(r2.reused).toBe(false);
    expect(r2.state.panels).toHaveLength(2);
    expect(r2.state.layoutMode).toBe("2");
  });

  it("protects pinned panels and enforces MAX_DESK_PANELS=4", () => {
    let state: DeskState = { ...DEFAULT_DESK_STATE, panels: [] };
    for (let i = 1; i <= MAX_DESK_PANELS; i += 1) {
      const res = jumpToDeskPanel(state, { botId: `bot-${i}` }, { openInNew: true });
      state = res.state;
    }
    expect(state.panels).toHaveLength(4);
    expect(state.layoutMode).toBe("4");

    // Pin all 4 panels
    state = {
      ...state,
      panels: state.panels.map((p) => ({ ...p, pinned: true })),
    };

    const fullRes = jumpToDeskPanel(state, { botId: "bot-5" });
    expect(fullRes.full).toBe(true);
    expect(fullRes.panelId).toBeNull();
    expect(fullRes.state.panels).toHaveLength(4);

    // Unpin panel #2 — Jump should replace #2 instead of active pinned panel #4
    const panel2Id = state.panels[1].panelId;
    state = {
      ...state,
      panels: state.panels.map((p, idx) => (idx === 1 ? { ...p, pinned: false } : p)),
    };
    const replaceRes = jumpToDeskPanel(state, { botId: "bot-5" });
    expect(replaceRes.full).toBe(false);
    expect(replaceRes.panelId).toBe(panel2Id);
    expect(replaceRes.state.panels[1].botId).toBe("bot-5");
    expect(replaceRes.state.panels[3].botId).toBe("bot-4");
  });

  it("closes panels cleanly with neighbor focus and swaps panels", () => {
    let state: DeskState = { ...DEFAULT_DESK_STATE, panels: [] };
    state = jumpToDeskPanel(state, { botId: "bot-a" }, { openInNew: true }).state;
    state = jumpToDeskPanel(state, { botId: "bot-b" }, { openInNew: true }).state;
    state = jumpToDeskPanel(state, { botId: "bot-c" }, { openInNew: true }).state;

    const [pA, pB, pC] = state.panels;
    const swapped = swapDeskPanels(state, pA.panelId, pC.panelId);
    expect(swapped.panels.map((p) => p.botId)).toEqual(["bot-c", "bot-b", "bot-a"]);

    const closed = closeDeskPanel({ ...swapped, activePanelId: pB.panelId }, pB.panelId);
    expect(closed.panels.map((p) => p.botId)).toEqual(["bot-c", "bot-a"]);
    expect(closed.activePanelId).toBe(pA.panelId);
  });

  it("picks the best session for a task and handles personal scope filtering", () => {
    const bot: BotBubble = {
      id: "bot-dev",
      name: "dev-bot",
      kind: "chat",
      repo: "agentos",
      status: "working",
      sessions: [
        { sessionId: "s-idle", kind: "chat", repo: "agentos", status: "idle" },
        { sessionId: "s-work", kind: "chat", repo: "agentos", status: "working" },
      ],
    };
    const tasks: BotTask[] = [
      {
        taskId: "t-1",
        botId: "s-idle",
        title: "Task 1",
        spec: "Run checks",
        status: "queued",
        deps: [],
        result: null,
        runId: null,
        createdAt: new Date().toISOString(),
      },
    ];

    expect(pickBestSessionForTask(bot, "t-1", tasks)).toBe("s-idle");
    expect(pickBestSessionForTask(bot, undefined, tasks)).toBe("s-work");

    expect(matchesPersonalScope({ createdBy: "dev@co.vn" }, "DEV@co.vn", [], [])).toBe(true);
    expect(matchesPersonalScope({ botId: "bot-dev" }, "other@co.vn", ["bot-dev"], [])).toBe(true);
    expect(matchesPersonalScope({ repo: "agentos" }, "other@co.vn", [], ["agentos"])).toBe(true);
    expect(matchesPersonalScope({ createdBy: "a@co.vn", botId: "x", repo: "y" }, "dev@co.vn", ["bot-dev"], ["agentos"])).toBe(false);

    expect(toggleDeskPin(["bot-a"], "bot-b")).toEqual(["bot-b", "bot-a"]);
    expect(toggleDeskPin(["bot-b", "bot-a"], "bot-b")).toEqual(["bot-a"]);
    expect(normalizeDeskTaskBucket("escalated")).toBe("failed");
    expect(normalizeDeskTaskBucket("in_progress")).toBe("active");
    expect(normalizeDeskTaskBucket("pending")).toBe("queued");
    expect(normalizeDeskTaskBucket("completed")).toBe("done");
  });

  it("flags destructive terminal commands while allowing safe commands", () => {
    expect(isRiskyTerminalCommand("rm -rf ./dist")).toEqual({ risky: true, code: "rm" });
    expect(isRiskyTerminalCommand("git push origin main --force")).toEqual({ risky: true, code: "git_force" });
    expect(isRiskyTerminalCommand("git reset --hard HEAD~1")).toEqual({ risky: true, code: "git_force" });
    expect(isRiskyTerminalCommand("DROP TABLE users;")).toEqual({ risky: true, code: "db_destructive" });
    expect(isRiskyTerminalCommand("kill -9 12345")).toEqual({ risky: true, code: "process_kill" });
    expect(isRiskyTerminalCommand("chmod -R 777 /var")).toEqual({ risky: true, code: "system_destructive" });

    expect(isRiskyTerminalCommand("git status")).toEqual({ risky: false, code: null });
    expect(isRiskyTerminalCommand("npm test -- --run")).toEqual({ risky: false, code: null });
    expect(isRiskyTerminalCommand("ls -la services/ui-v2")).toEqual({ risky: false, code: null });
  });

  it("saves layout presets into localStorage and auto-restores splitRatio, paused, scrollTop, and default preset on reload", () => {
    window.localStorage.clear();
    expect(clampSplitRatio(0.05)).toBe(0.28);
    expect(clampSplitRatio(0.95)).toBe(0.72);
    expect(defaultSplitRatioForMode("2")).toBe(0.5);
    expect(defaultSplitRatioForMode("3")).toBe(0.57);

    let state: DeskState = {
      ...DEFAULT_DESK_STATE,
      layoutMode: "4",
      splitRatio: 0.62,
      sidebarCollapsed: true,
      panels: [],
    };
    state = jumpToDeskPanel(state, { botId: "bot-a", sessionId: "s-a" }, { openInNew: true }).state;
    state = jumpToDeskPanel(state, { botId: "bot-b", sessionId: "s-b" }, { openInNew: true }).state;
    state = {
      ...state,
      panels: state.panels.map((p, idx) =>
        idx === 0 ? { ...p, paused: true, scrollTop: 420 } : { ...p, paused: false, scrollTop: 88 },
      ),
    };

    const saved = saveLayoutPreset(state, "Grid 4 Debug", true);
    expect(saved.state.layoutPresets).toHaveLength(1);
    expect(saved.state.defaultLayoutPresetId).toBe(saved.preset.id);
    expect(saved.preset.splitRatio).toBe(0.62);
    expect(saved.preset.panels[0].paused).toBe(true);
    expect(saved.preset.panels[0].scrollTop).toBe(420);
    saveDeskState("dev@test.local", saved.state);

    // Simulate next session starting with empty panels & temporarily changed layoutMode/splitRatio
    const raw = JSON.parse(window.localStorage.getItem("agentos.dev_desk.v1.dev@test.local")!);
    raw.panels = [];
    raw.layoutMode = "1";
    raw.splitRatio = 0.5;
    raw.sidebarCollapsed = false;
    window.localStorage.setItem("agentos.dev_desk.v1.dev@test.local", JSON.stringify(raw));

    const restored = loadDeskState("dev@test.local");
    expect(restored.layoutMode).toBe("4");
    expect(restored.splitRatio).toBe(0.62);
    expect(restored.sidebarCollapsed).toBe(true);
    expect(restored.panels.map((p) => p.botId)).toEqual(["bot-a", "bot-b"]);
    expect(restored.panels[0].paused).toBe(true);
    expect(restored.panels[0].scrollTop).toBe(420);
    expect(restored.panels[1].scrollTop).toBe(88);

    // Apply, unset default, and delete preset
    const applied = applyLayoutPreset({ ...restored, layoutMode: "1", splitRatio: 0.4, panels: [] }, saved.preset);
    expect(applied.layoutMode).toBe("4");
    expect(applied.splitRatio).toBe(0.62);
    expect(applied.panels).toHaveLength(2);
    expect(applied.panels[0].paused).toBe(true);
    expect(applied.panels[0].scrollTop).toBe(420);

    const toggled = toggleDefaultLayoutPreset(applied, saved.preset.id);
    expect(toggled.defaultLayoutPresetId).toBeNull();

    const deleted = deleteLayoutPreset(saved.state, saved.preset.id);
    expect(deleted.layoutPresets).toHaveLength(0);
    expect(deleted.defaultLayoutPresetId).toBeNull();
  });
});
