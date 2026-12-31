/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { SessionPanel } from "@/components/company/SessionPanel";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { VRBaDevChatWidgetBody } from "./VRBaDevChatWidgetBody";
import { VRJiraSyncWidgetBody } from "./VRJiraSyncWidgetBody";
import type { BaDevDeskSummary, BaDevThread } from "./vrBaDevSync";
import { formatCountdown, type DeskTodoItem } from "./vrDeskTools";
import type { JiraSyncedIssue } from "./vrJiraSync";
import {
  closeTaskChatPanel,
  getColSpanClass,
  loadTaskChatPanels,
  MAX_VISIBLE_TASK_CHATS,
  minimizeTaskChatPanel,
  openTaskChatPanel,
  partitionTaskChatPanels,
  restoreTaskChatPanel,
  saveTaskChatPanels,
  type TaskChatPanelItem,
  type TaskChatSource,
} from "./vrTaskChatGrid";

export type DeskOSScreen = "work" | "home";

export interface VRDeskOSWorkspaceProps {
  userKey?: string | null;
  displayUserName: string;
  orgId?: string;
  clockText: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  sentGateIds: Set<string>;
  gateDeliveries: Record<string, GateDeliveryState>;
  sessionToBotId: Map<string, string>;
  onResolveGate: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
  // Shared Home tools state
  todos: DeskTodoItem[];
  onAddTodo: (text: string) => void;
  onToggleTodo: (id: string) => void;
  onDeleteTodo: (id: string) => void;
  onClearDoneTodos: () => void;
  notes: string;
  onChangeNotes: (text: string) => void;
  timerSeconds: number;
  timerRunning: boolean;
  timerDurationMin: number;
  onSelectTimerDuration: (min: number) => void;
  onToggleTimer: () => void;
  onResetTimer: () => void;
  customWidgetCount: number;
  // Quick modal triggers & view switches
  onOpenWidgetGallery: () => void;
  onOpenBulkLauncher: () => void;
  onOpenBriefing: () => void;
  onOpenPalette: () => void;
  onOpenDeskSettings?: () => void;
  onSwitchToVR3D: () => void;
  onSwitchTo2D: () => void;
  onNotify?: (msg: string) => void;
  /** Optional override for initial screen ("work" default) */
  initialScreen?: DeskOSScreen;
}

const TIMER_PRESETS = [25, 50, 15, 5];

function sourceBadgeMeta(source: TaskChatSource): {
  label: string;
  ring: string;
  chip: string;
} {
  if (source === "jira") {
    return {
      label: "JIRA",
      ring: "border-amber-400/70 bg-amber-500/18 text-amber-100",
      chip: "text-amber-300",
    };
  }
  if (source === "ai") {
    return {
      label: "AI",
      ring: "border-sky-400/70 bg-sky-500/18 text-sky-100",
      chip: "text-sky-300",
    };
  }
  return {
    label: "BA↔DEV",
    ring: "border-violet-400/70 bg-violet-500/18 text-violet-100",
    chip: "text-violet-300",
  };
}

function getBubbleInitials(panel: TaskChatPanelItem): string {
  if (panel.jiraKey) {
    const parts = panel.jiraKey.split("-");
    const num = parts[1];
    return num ? num.slice(0, 3) : panel.jiraKey.slice(0, 3).toUpperCase();
  }
  const words = panel.title.trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) {
    return `${words[0][0] ?? ""}${words[1][0] ?? ""}`.toUpperCase();
  }
  return (panel.title.trim().slice(0, 2) || "TC").toUpperCase();
}

export function VRDeskOSWorkspace({
  userKey,
  displayUserName,
  orgId,
  clockText,
  bots,
  gates,
  companyTasks,
  sentGateIds,
  gateDeliveries,
  sessionToBotId,
  onResolveGate,
  onOpenTicket,
  todos,
  onAddTodo,
  onToggleTodo,
  onDeleteTodo,
  onClearDoneTodos,
  notes,
  onChangeNotes,
  timerSeconds,
  timerRunning,
  timerDurationMin,
  onSelectTimerDuration,
  onToggleTimer,
  onResetTimer,
  customWidgetCount,
  onOpenWidgetGallery,
  onOpenBulkLauncher,
  onOpenBriefing,
  onOpenPalette,
  onOpenDeskSettings,
  onSwitchToVR3D,
  onSwitchTo2D,
  onNotify,
  initialScreen = "work",
}: VRDeskOSWorkspaceProps) {
  const [screen, setScreen] = useState<DeskOSScreen>(initialScreen);
  const [panels, setPanels] = useState<TaskChatPanelItem[]>(() => loadTaskChatPanels(userKey));
  const [maximizedId, setMaximizedId] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [addKind, setAddKind] = useState<"firebase" | "ai">("firebase");
  const [newTitle, setNewTitle] = useState("");
  const [newJiraKey, setNewJiraKey] = useState("");
  const [selectedBotId, setSelectedBotId] = useState<string>(bots[0]?.id ?? "");
  const [todoDraft, setTodoDraft] = useState("");
  const [baSummary, setBaSummary] = useState<BaDevDeskSummary>({
    threadCount: 0,
    openBlockers: 0,
    decisionCount: 0,
  });
  const [knownThreads, setKnownThreads] = useState<BaDevThread[]>([]);
  const [aiPrefills, setAiPrefills] = useState<Record<string, { text: string; version: number }>>({});
  const [refreshTicks, setRefreshTicks] = useState<Record<string, number>>({});
  const addMenuRef = useRef<HTMLDivElement>(null);

  const botMap = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);

  useEffect(() => {
    saveTaskChatPanels(userKey, panels);
  }, [panels, userKey]);

  useEffect(() => {
    if (!selectedBotId && bots[0]?.id) {
      setSelectedBotId(bots[0].id);
    }
  }, [bots, selectedBotId]);

  useEffect(() => {
    if (!addOpen) return undefined;
    const onDocClick = (e: MouseEvent) => {
      if (addMenuRef.current && !addMenuRef.current.contains(e.target as Node)) {
        setAddOpen(false);
      }
    };
    window.addEventListener("click", onDocClick);
    return () => window.removeEventListener("click", onDocClick);
  }, [addOpen]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (addOpen) {
          setAddOpen(false);
        } else if (maximizedId) {
          setMaximizedId(null);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [addOpen, maximizedId]);

  const { visible, minimized, placement } = useMemo(
    () => partitionTaskChatPanels(panels),
    [panels],
  );

  // Clear maximized if panel was minimized or closed
  useEffect(() => {
    if (maximizedId && !visible.some((p) => p.id === maximizedId)) {
      setMaximizedId(null);
    }
  }, [maximizedId, visible]);

  const workingCount = useMemo(() => bots.filter((b) => b.status === "working").length, [bots]);
  const failedTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed").length,
    [companyTasks],
  );
  const doneTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "done").length,
    [companyTasks],
  );
  const activeTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "active").length,
    [companyTasks],
  );
  const totalOpenBlockers = useMemo(() => {
    const fromPanels = panels.reduce((sum, p) => sum + (p.openBlockers ?? 0), 0);
    return Math.max(baSummary.openBlockers, fromPanels);
  }, [baSummary.openBlockers, panels]);
  const openTodosCount = useMemo(() => todos.filter((t) => !t.done).length, [todos]);

  const openPanelWithNotice = useCallback(
    (incoming: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">) => {
      setPanels((prev) => {
        const beforeVisible = prev.filter((p) => !p.minimized).map((p) => p.id);
        const next = openTaskChatPanel(prev, incoming, Date.now());
        const afterMin = next.filter((p) => p.minimized && beforeVisible.includes(p.id));
        if (afterMin.length > 0 && afterMin[0].id !== incoming.id) {
          onNotify?.(`Đã tự thu gọn “${afterMin[0].title}” xuống khay Messenger để giữ tối đa ${MAX_VISIBLE_TASK_CHATS} khung.`);
        }
        return next;
      });
      setScreen("work");
    },
    [onNotify],
  );

  const handleCreateTaskChat = (e: FormEvent) => {
    e.preventDefault();
    if (addKind === "ai") {
      const targetBot = botMap.get(selectedBotId) ?? bots[0];
      if (!targetBot) return;
      openPanelWithNotice({
        id: `ai_${targetBot.id}`,
        source: "ai",
        title: targetBot.name,
        botId: targetBot.id,
      });
      setAddOpen(false);
      return;
    }
    const cleanTitle = newTitle.trim() || (newJiraKey.trim() ? `Trao đổi ${newJiraKey.trim().toUpperCase()}` : "Task Chat mới");
    const cleanKey = newJiraKey.trim().toUpperCase() || undefined;
    openPanelWithNotice({
      id: cleanKey ? `jira_${cleanKey}` : `tc_${Date.now()}`,
      source: cleanKey ? "jira" : "firebase",
      title: cleanTitle,
      jiraKey: cleanKey,
    });
    setNewTitle("");
    setNewJiraKey("");
    setAddOpen(false);
  };

  const handleOpenJiraIssue = useCallback(
    (_prompt: string, issue: JiraSyncedIssue) => {
      openPanelWithNotice({
        id: `jira_${issue.key}`,
        source: "jira",
        title: issue.summary || issue.key,
        jiraKey: issue.key,
      });
    },
    [openPanelWithNotice],
  );

  const handleSendContextToAI = useCallback(
    (prompt: string, thread: BaDevThread) => {
      const targetBot = bots[0];
      if (!targetBot) {
        onNotify?.("Chưa có AI agent nào sẵn sàng.");
        return;
      }
      const aiPanelId = `ai_${targetBot.id}`;
      openPanelWithNotice({
        id: aiPanelId,
        source: "ai",
        title: thread.jiraKey ? `${targetBot.name} · ${thread.jiraKey}` : targetBot.name,
        botId: targetBot.id,
      });
      setAiPrefills((prev) => ({
        ...prev,
        [aiPanelId]: {
          text: prompt,
          version: (prev[aiPanelId]?.version ?? 0) + 1,
        },
      }));
      onNotify?.(`Đã chuyển ngữ cảnh ${thread.jiraKey || thread.title} sang AI (${targetBot.name}).`);
    },
    [bots, onNotify, openPanelWithNotice],
  );

  const handleSwitchPanelToAI = useCallback(
    (panel: TaskChatPanelItem) => {
      const targetBot = bots[0];
      if (!targetBot) {
        onNotify?.("Chưa có AI agent nào sẵn sàng.");
        return;
      }
      const aiPanelId = `ai_${targetBot.id}`;
      openPanelWithNotice({
        id: aiPanelId,
        source: "ai",
        title: panel.jiraKey ? `${targetBot.name} · ${panel.jiraKey}` : targetBot.name,
        botId: targetBot.id,
      });
      const prompt = panel.jiraKey
        ? `Hãy đọc ngữ cảnh task [${panel.jiraKey}] ${panel.title} và đề xuất hướng triển khai cụ thể.`
        : `Hãy hỗ trợ phân tích và triển khai cho task "${panel.title}".`;
      setAiPrefills((prev) => ({
        ...prev,
        [aiPanelId]: {
          text: prompt,
          version: (prev[aiPanelId]?.version ?? 0) + 1,
        },
      }));
    },
    [bots, onNotify, openPanelWithNotice],
  );

  const handleMinimize = useCallback((id: string) => {
    setPanels((prev) => minimizeTaskChatPanel(prev, id));
    setMaximizedId((prev) => (prev === id ? null : prev));
  }, []);

  const handleRestore = useCallback(
    (id: string) => {
      setPanels((prev) => {
        const beforeVisible = prev.filter((p) => !p.minimized).map((p) => p.id);
        const next = restoreTaskChatPanel(prev, id, Date.now());
        const autoMin = next.find((p) => p.minimized && beforeVisible.includes(p.id));
        if (autoMin && autoMin.id !== id) {
          onNotify?.(`Đã tự thu gọn “${autoMin.title}” xuống góc phải để mở lại task này.`);
        }
        return next;
      });
      setScreen("work");
    },
    [onNotify],
  );

  const handleClose = useCallback((id: string) => {
    setPanels((prev) => closeTaskChatPanel(prev, id));
    setMaximizedId((prev) => (prev === id ? null : prev));
  }, []);

  const handlePromoteToWideBottom = useCallback((id: string) => {
    setPanels((prev) => {
      const target = prev.find((p) => p.id === id);
      if (!target) return prev;
      const others = prev.filter((p) => p.id !== id);
      return [...others, { ...target, lastActiveAt: Date.now() }];
    });
  }, []);

  const handleTouchPanel = useCallback((id: string) => {
    setPanels((prev) =>
      prev.map((p) => (p.id === id ? { ...p, lastActiveAt: Date.now() } : p)),
    );
  }, []);

  const handleThreadsLoaded = useCallback((list: BaDevThread[]) => {
    setKnownThreads(list);
    setPanels((prev) => {
      let changed = false;
      const byId = new Map(list.map((t) => [t.id, t]));
      const byKey = new Map(list.filter((t) => t.jiraKey).map((t) => [t.jiraKey!.toUpperCase(), t]));
      const next = prev.map((p) => {
        const matched =
          (p.threadId ? byId.get(p.threadId) : undefined) ??
          (p.jiraKey ? byKey.get(p.jiraKey.toUpperCase()) : undefined);
        if (!matched) return p;
        const blockers = matched.openBlockerCount ?? 0;
        if (p.threadId === matched.id && (p.openBlockers ?? 0) === blockers) return p;
        changed = true;
        return { ...p, threadId: matched.id, openBlockers: blockers };
      });
      return changed ? next : prev;
    });
  }, []);

  const handleThreadCreated = useCallback(
    (panelId: string, threadId: string, title: string, jiraKey: string) => {
      setPanels((prev) =>
        prev.map((p) =>
          p.id === panelId
            ? { ...p, threadId, title: title || p.title, jiraKey: jiraKey || p.jiraKey }
            : p,
        ),
      );
    },
    [],
  );

  const handleTodoSubmit = (e: FormEvent) => {
    e.preventDefault();
    const clean = todoDraft.trim();
    if (!clean) return;
    onAddTodo(clean);
    setTodoDraft("");
  };

  const renderedPanels = useMemo(() => {
    if (maximizedId) {
      const target = visible.find((p) => p.id === maximizedId);
      if (target) return [target];
    }
    return visible;
  }, [maximizedId, visible]);

  const gridRowsClass =
    maximizedId || placement.rows === 1
      ? "grid-rows-1"
      : "grid-rows-2";

  return (
    <div
      className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-[#060a14] text-slate-100"
      data-testid="desk-os-workspace"
    >
      {/* Clean Single-Row OS Header */}
      <header className="relative z-30 flex h-11 shrink-0 items-center justify-between gap-3 border-b border-white/[0.08] bg-[#0a1020]/90 px-3 backdrop-blur-md">
        {/* Left: Primary View Switcher (Work Grid vs Home Widgets) */}
        <div className="flex items-center gap-2">
          <div
            className="inline-flex items-center rounded-lg bg-white/[0.05] p-0.5"
            role="tablist"
            aria-label="Chuyển màn hình Desk OS"
          >
            <button
              type="button"
              role="tab"
              aria-selected={screen === "work"}
              onClick={() => setScreen("work")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                screen === "work"
                  ? "bg-white/[0.14] text-white"
                  : "text-slate-400 hover:text-slate-100"
              }`}
              data-testid="desk-os-tab-work"
            >
              <span>Làm việc</span>
              <span className="font-mono text-[10px] tabular-nums opacity-75">
                {`${visible.length}/${MAX_VISIBLE_TASK_CHATS}`}
              </span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={screen === "home"}
              onClick={() => setScreen("home")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                screen === "home"
                  ? "bg-white/[0.14] text-white"
                  : "text-slate-400 hover:text-slate-100"
              }`}
              data-testid="desk-os-tab-home"
            >
              <span>Home</span>
              {(totalOpenBlockers > 0 || gates.length > 0) && (
                <span className="font-mono text-[10px] tabular-nums text-amber-300">
                  {totalOpenBlockers + gates.length}
                </span>
              )}
            </button>
          </div>

          <span className="hidden text-[11px] text-slate-500 sm:inline whitespace-nowrap">
            {displayUserName}
          </span>
        </div>

        {/* Center: Dynamic Grid Indicator + New Task Chat trigger */}
        <div className="flex items-center gap-2">
          {screen === "work" && (
            <span
              className="hidden font-mono text-[11px] tabular-nums text-slate-400 md:inline whitespace-nowrap"
              data-testid="desk-os-grid-label"
            >
              {maximizedId ? "Phóng to" : placement.label}
            </span>
          )}

          <div ref={addMenuRef} className="relative">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setAddOpen((v) => !v);
              }}
              className="inline-flex h-7 items-center gap-1 rounded-md border border-sky-400/45 bg-sky-500/18 px-2.5 text-[11px] font-medium text-sky-50 whitespace-nowrap transition-colors hover:bg-sky-500/28"
              data-testid="desk-os-add-task-btn"
            >
              <span aria-hidden="true">+</span>
              <span>Task Chat</span>
            </button>

            {addOpen && (
              <div
                onClick={(e) => e.stopPropagation()}
                className="absolute right-0 top-full z-40 mt-1.5 w-80 rounded-xl border border-white/12 bg-[#0d1424] p-3 shadow-2xl md:left-1/2 md:right-auto md:-translate-x-1/2"
                data-testid="desk-os-add-menu"
              >
                <div className="mb-2.5 grid grid-cols-2 gap-1 rounded-lg bg-white/[0.05] p-0.5">
                  <button
                    type="button"
                    onClick={() => setAddKind("firebase")}
                    className={`rounded-md py-1 text-[11px] font-medium transition-colors ${
                      addKind === "firebase" ? "bg-white/[0.14] text-white" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    BA ↔ DEV Live
                  </button>
                  <button
                    type="button"
                    onClick={() => setAddKind("ai")}
                    className={`rounded-md py-1 text-[11px] font-medium transition-colors ${
                      addKind === "ai" ? "bg-white/[0.14] text-white" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    AI Agent
                  </button>
                </div>

                <form onSubmit={handleCreateTaskChat} className="flex flex-col gap-2">
                  {addKind === "firebase" ? (
                    <>
                      <input
                        value={newTitle}
                        onChange={(e) => setNewTitle(e.target.value)}
                        placeholder="Tên task (vd: Thanh toán QR)…"
                        className="w-full rounded-md border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                        data-testid="desk-os-new-title"
                      />
                      <input
                        value={newJiraKey}
                        onChange={(e) => setNewJiraKey(e.target.value)}
                        placeholder="Mã Jira (tuỳ chọn, vd: PAY-104)"
                        className="w-full rounded-md border border-white/10 bg-white/[0.04] px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                        data-testid="desk-os-new-jira"
                      />
                    </>
                  ) : (
                    <select
                      value={selectedBotId}
                      onChange={(e) => setSelectedBotId(e.target.value)}
                      className="w-full rounded-md border border-white/10 bg-[#0b1220] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                    >
                      {bots.length === 0 ? (
                        <option value="">Chưa có AI agent</option>
                      ) : (
                        bots.map((b) => (
                          <option key={b.id} value={b.id}>
                            {`${b.name} · ${b.kind}`}
                          </option>
                        ))
                      )}
                    </select>
                  )}

                  <button
                    type="submit"
                    disabled={addKind === "ai" && bots.length === 0}
                    className="rounded-md border border-sky-400/45 bg-sky-500/20 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500/30 disabled:opacity-45"
                    data-testid="desk-os-create-submit"
                  >
                    {addKind === "ai" ? "Mở khung AI" : "Mở Task Chat"}
                  </button>
                </form>

                {addKind === "firebase" && knownThreads.length > 0 && (
                  <div className="mt-2.5 border-t border-white/[0.08] pt-2">
                    <div className="mb-1 text-[10px] font-medium text-slate-400">
                      Luồng BA ↔ DEV gần đây
                    </div>
                    <div className="max-h-36 space-y-0.5 overflow-y-auto">
                      {knownThreads.slice(0, 6).map((th) => (
                        <button
                          key={th.id}
                          type="button"
                          onClick={() => {
                            openPanelWithNotice({
                              id: th.jiraKey ? `jira_${th.jiraKey}` : `th_${th.id}`,
                              source: th.jiraKey ? "jira" : "firebase",
                              title: th.title,
                              jiraKey: th.jiraKey || undefined,
                              threadId: th.id,
                              openBlockers: th.openBlockerCount ?? 0,
                            });
                            setAddOpen(false);
                          }}
                          className="flex w-full items-center justify-between gap-2 rounded-md px-2 py-1 text-left text-[11px] text-slate-200 hover:bg-white/[0.08]"
                        >
                          <span className="truncate">{th.jiraKey ? `${th.jiraKey} · ${th.title}` : th.title}</span>
                          {(th.openBlockerCount ?? 0) > 0 && (
                            <span className="shrink-0 font-mono text-[10px] tabular-nums text-amber-300">
                              {th.openBlockerCount}
                            </span>
                          )}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Right: Clock, Pomodoro indicator, Mode Switches */}
        <div className="flex shrink-0 items-center gap-1.5">
          {timerRunning && (
            <button
              type="button"
              onClick={() => setScreen("home")}
              className="rounded-md bg-sky-500/18 px-2 py-0.5 font-mono text-[11px] tabular-nums text-sky-200 hover:bg-sky-500/28"
            >
              {formatCountdown(timerSeconds)}
            </button>
          )}
          <span className="hidden font-mono text-[11px] tabular-nums text-slate-400 sm:inline">
            {clockText}
          </span>
          <button
            type="button"
            onClick={onOpenPalette}
            title="Tìm nhanh (Ctrl+K)"
            className="rounded-md px-2 py-1 text-[11px] text-slate-300 hover:bg-white/[0.08] hover:text-white whitespace-nowrap"
          >
            Tìm
          </button>
          {onOpenDeskSettings && (
            <button
              type="button"
              onClick={onOpenDeskSettings}
              className="rounded-md px-2 py-1 text-[11px] text-slate-300 hover:bg-white/[0.08] hover:text-white whitespace-nowrap"
            >
              Cài đặt
            </button>
          )}
          <button
            type="button"
            onClick={onSwitchToVR3D}
            className="rounded-md border border-white/12 px-2 py-1 text-[11px] font-medium text-slate-200 hover:bg-white/[0.08] hover:text-white whitespace-nowrap"
            data-testid="desk-os-switch-vr3d"
          >
            Bàn 3D
          </button>
          <button
            type="button"
            onClick={onSwitchTo2D}
            className="rounded-md border border-white/12 px-2 py-1 text-[11px] font-medium text-slate-200 hover:bg-white/[0.08] hover:text-white whitespace-nowrap"
            data-testid="desk-os-switch-2d"
          >
            2D
          </button>
        </div>
      </header>

      {/* Main Content Stage */}
      {screen === "home" ? (
        <div
          className="min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-6"
          data-testid="desk-os-home-screen"
        >
          <div className="mx-auto flex max-w-6xl flex-col gap-6">
            {/* App Icons Launcher Row with Real Notification Badges */}
            <section>
              <div className="mb-3 flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold tracking-tight text-slate-100">
                  Ứng dụng nhanh
                </h2>
                <span className="text-[11px] text-slate-500">
                  Chạm để mở ngay widget hoặc đưa task vào lưới chat
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
                {[
                  {
                    id: "app-chat",
                    label: "Task Chat",
                    sub: `${visible.length} đang mở`,
                    badge: totalOpenBlockers,
                    accent: "text-violet-300 border-violet-400/25 bg-violet-500/[0.08]",
                    onClick: () => setScreen("work"),
                  },
                  {
                    id: "app-ai",
                    label: "AI Agents",
                    sub: `${workingCount} đang chạy`,
                    badge: bots.filter((b) => b.status === "blocked").length,
                    accent: "text-sky-300 border-sky-400/25 bg-sky-500/[0.08]",
                    onClick: () => {
                      const first = bots[0];
                      if (first) {
                        openPanelWithNotice({
                          id: `ai_${first.id}`,
                          source: "ai",
                          title: first.name,
                          botId: first.id,
                        });
                      } else {
                        setScreen("work");
                      }
                    },
                  },
                  {
                    id: "app-gates",
                    label: "Gates chờ duyệt",
                    sub: `${gates.length} yêu cầu`,
                    badge: gates.length,
                    accent: "text-amber-300 border-amber-400/25 bg-amber-500/[0.08]",
                    onClick: onOpenBulkLauncher,
                  },
                  {
                    id: "app-widgets",
                    label: "Kho Widget",
                    sub: `${customWidgetCount} tùy chỉnh`,
                    badge: 0,
                    accent: "text-emerald-300 border-emerald-400/25 bg-emerald-500/[0.08]",
                    onClick: onOpenWidgetGallery,
                  },
                  {
                    id: "app-todo",
                    label: "Checklist",
                    sub: `${openTodosCount} việc còn`,
                    badge: openTodosCount,
                    accent: "text-cyan-300 border-cyan-400/25 bg-cyan-500/[0.08]",
                    onClick: () => {
                      const el = document.getElementById("desk-os-todo-input");
                      el?.focus();
                    },
                  },
                  {
                    id: "app-briefing",
                    label: "Briefing ca",
                    sub: "Tóm tắt ngày",
                    badge: failedTasksCount,
                    accent: "text-rose-300 border-rose-400/25 bg-rose-500/[0.08]",
                    onClick: onOpenBriefing,
                  },
                ].map((app) => (
                  <button
                    key={app.id}
                    type="button"
                    onClick={app.onClick}
                    className={`relative flex flex-col items-start gap-1 rounded-xl border p-3 text-left transition-colors hover:bg-white/[0.09] ${app.accent}`}
                    data-testid={`desk-os-${app.id}`}
                  >
                    {app.badge > 0 && (
                      <span
                        className="absolute right-2.5 top-2.5 rounded-full bg-white/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-white"
                        data-testid={`desk-os-badge-${app.id}`}
                      >
                        {app.badge}
                      </span>
                    )}
                    <span className="text-xs font-semibold text-slate-100 whitespace-nowrap">
                      {app.label}
                    </span>
                    <span className="text-[11px] tabular-nums text-slate-400 whitespace-nowrap">
                      {app.sub}
                    </span>
                  </button>
                ))}
              </div>
            </section>

            {/* Home Widgets Bento Grid */}
            <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              {/* Jira Sync Widget */}
              <div className="flex min-h-[290px] flex-col rounded-xl border border-white/[0.09] bg-[#0b1222]/85 p-3.5 lg:col-span-2">
                <div className="mb-2.5 flex items-center justify-between gap-2">
                  <div>
                    <h3 className="text-xs font-semibold text-slate-100">Jira Sync (RAI MCP)</h3>
                    <p className="text-[11px] text-slate-500">
                      Bấm vào issue để mở thẳng thành 1 Task Chat Panel trong màn làm việc
                    </p>
                  </div>
                </div>
                <div className="min-h-0 flex-1 overflow-y-auto">
                  <VRJiraSyncWidgetBody onSendIssueToCenter={handleOpenJiraIssue} />
                </div>
              </div>

              {/* KPI Summary Widget */}
              <div className="flex flex-col justify-between gap-3 rounded-xl border border-white/[0.09] bg-[#0b1222]/85 p-3.5">
                <div>
                  <h3 className="text-xs font-semibold text-slate-100">Chỉ số công việc</h3>
                  <p className="text-[11px] text-slate-500">Tổng hợp thời gian thực</p>
                </div>
                <div className="grid grid-cols-2 gap-3 pt-1">
                  <div className="border-t border-white/[0.07] pt-2">
                    <div className="text-[11px] text-slate-400">Agent chạy</div>
                    <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-emerald-300">
                      {workingCount}
                    </div>
                  </div>
                  <div className="border-t border-white/[0.07] pt-2">
                    <div className="text-[11px] text-slate-400">Gate chờ</div>
                    <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-amber-300">
                      {gates.length}
                    </div>
                  </div>
                  <div className="border-t border-white/[0.07] pt-2">
                    <div className="text-[11px] text-slate-400">Task active</div>
                    <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-sky-300">
                      {activeTasksCount}
                    </div>
                  </div>
                  <div className="border-t border-white/[0.07] pt-2">
                    <div className="text-[11px] text-slate-400">Hoàn thành</div>
                    <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-slate-100">
                      {doneTasksCount}
                    </div>
                  </div>
                </div>
                <div className="flex items-center justify-between border-t border-white/[0.07] pt-2.5 text-[11px] text-slate-400">
                  <span>{`Lỗi cần xem: ${failedTasksCount}`}</span>
                  <button
                    type="button"
                    onClick={onOpenWidgetGallery}
                    className="text-sky-300 hover:text-sky-200 hover:underline whitespace-nowrap"
                  >
                    Quản lý Widget →
                  </button>
                </div>
              </div>

              {/* Checklist Widget */}
              <div className="flex min-h-[250px] flex-col gap-2.5 rounded-xl border border-white/[0.09] bg-[#0b1222]/85 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-semibold text-slate-100">
                    Checklist hôm nay
                    <span className="ml-1.5 font-mono text-[10px] tabular-nums text-slate-500">
                      {`${openTodosCount}/${todos.length}`}
                    </span>
                  </h3>
                  {todos.some((t) => t.done) && (
                    <button
                      type="button"
                      onClick={onClearDoneTodos}
                      className="text-[10.5px] text-slate-400 hover:text-slate-100"
                    >
                      Dọn mục xong
                    </button>
                  )}
                </div>
                <form onSubmit={handleTodoSubmit} className="flex items-center gap-1.5">
                  <input
                    id="desk-os-todo-input"
                    value={todoDraft}
                    onChange={(e) => setTodoDraft(e.target.value)}
                    placeholder="Thêm việc cần làm…"
                    className="min-w-0 flex-1 rounded-md border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                  />
                  <button
                    type="submit"
                    disabled={!todoDraft.trim()}
                    className="rounded-md bg-sky-500/20 px-2.5 py-1.5 text-xs font-medium text-sky-100 hover:bg-sky-500/30 disabled:opacity-45"
                  >
                    Thêm
                  </button>
                </form>
                <div className="min-h-0 flex-1 space-y-1 overflow-y-auto">
                  {todos.length === 0 ? (
                    <p className="py-4 text-center text-[11px] text-slate-500">
                      Chưa có đầu việc cá nhân nào.
                    </p>
                  ) : (
                    todos.map((item) => (
                      <div
                        key={item.id}
                        className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-white/[0.04]"
                      >
                        <input
                          type="checkbox"
                          checked={item.done}
                          onChange={() => onToggleTodo(item.id)}
                          className="h-3.5 w-3.5 accent-sky-400"
                        />
                        <span
                          className={`min-w-0 flex-1 truncate text-xs ${
                            item.done ? "text-slate-500 line-through" : "text-slate-200"
                          }`}
                        >
                          {item.text}
                        </span>
                        <button
                          type="button"
                          onClick={() => onDeleteTodo(item.id)}
                          aria-label="Xoá việc"
                          className="text-xs text-slate-500 hover:text-rose-300"
                        >
                          ×
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Pomodoro Focus Widget */}
              <div className="flex min-h-[250px] flex-col justify-between gap-3 rounded-xl border border-white/[0.09] bg-[#0b1222]/85 p-3.5">
                <div>
                  <h3 className="text-xs font-semibold text-slate-100">Pomodoro & Tập trung</h3>
                  <p className="text-[11px] text-slate-500">Đồng bộ xuyên suốt cả màn làm việc</p>
                </div>
                <div className="text-center font-mono text-4xl font-semibold tracking-tight tabular-nums text-white">
                  {formatCountdown(timerSeconds)}
                </div>
                <div className="flex flex-wrap items-center justify-center gap-1">
                  {TIMER_PRESETS.map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => onSelectTimerDuration(m)}
                      className={`rounded-md px-2 py-1 font-mono text-[11px] tabular-nums transition-colors ${
                        timerDurationMin === m
                          ? "bg-white/[0.14] text-white"
                          : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-100"
                      }`}
                    >
                      {`${m}p`}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={onToggleTimer}
                    className="flex-1 rounded-md border border-sky-400/45 bg-sky-500/20 py-1.5 text-xs font-medium text-white hover:bg-sky-500/30"
                  >
                    {timerRunning ? "Tạm dừng" : "Bắt đầu"}
                  </button>
                  <button
                    type="button"
                    onClick={onResetTimer}
                    className="rounded-md border border-white/12 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/[0.08] hover:text-white"
                  >
                    Đặt lại
                  </button>
                </div>
              </div>

              {/* Quick Notes Widget */}
              <div className="flex min-h-[250px] flex-col gap-2 rounded-xl border border-white/[0.09] bg-[#0b1222]/85 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-semibold text-slate-100">Quick Notes</h3>
                  <span className="font-mono text-[10px] tabular-nums text-slate-500">
                    {`${notes.length} ký tự`}
                  </span>
                </div>
                <textarea
                  value={notes}
                  onChange={(e) => onChangeNotes(e.target.value)}
                  placeholder="Ghi chú nhanh spec, checklist review, hoặc câu hỏi cho BA…"
                  className="min-h-0 flex-1 resize-none rounded-md border border-white/10 bg-white/[0.03] p-2.5 text-xs leading-relaxed text-slate-200 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                />
              </div>
            </section>
          </div>
        </div>
      ) : (
        /* Main Work Screen — Dynamic 1..6 Task Chat Grid */
        <main className="relative flex min-h-0 flex-1 flex-col overflow-hidden p-2.5">
          {visible.length === 0 ? (
            <div
              className="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 rounded-xl border border-dashed border-white/15 bg-[#090f1d]/70 p-6 text-center"
              data-testid="desk-os-empty"
            >
              <div className="max-w-md space-y-1.5">
                <h2 className="text-sm font-semibold text-slate-100">
                  Chưa có Task Chat nào đang mở trên lưới
                </h2>
                <p className="text-xs leading-relaxed text-slate-400">
                  Mở tối đa 6 khung cùng lúc (1 full → 2 chia đôi → 3 cột → 4 (3+1) → 5 (3+2) → 6 (3+3)). Bấm − trên từng khung để thu gọn xuống bong bóng góc phải.
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    openPanelWithNotice({
                      id: `tc_${Date.now()}`,
                      source: "firebase",
                      title: "Task Chat BA ↔ DEV",
                    })
                  }
                  className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3.5 py-2 text-xs font-medium text-white hover:bg-sky-500/30"
                  data-testid="desk-os-empty-open-chat"
                >
                  + Mở Task Chat mới
                </button>
                {bots.length > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      openPanelWithNotice({
                        id: `ai_${bots[0].id}`,
                        source: "ai",
                        title: bots[0].name,
                        botId: bots[0].id,
                      })
                    }
                    className="rounded-lg border border-white/14 bg-white/[0.05] px-3.5 py-2 text-xs font-medium text-slate-100 hover:bg-white/[0.1]"
                    data-testid="desk-os-empty-open-ai"
                  >
                    {`+ Mở AI (${bots[0].name})`}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setScreen("home")}
                  className="rounded-lg border border-white/14 bg-transparent px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-white/[0.06] hover:text-white"
                >
                  Chọn từ Jira / Home
                </button>
              </div>
            </div>
          ) : (
            <div
              className={`grid min-h-0 flex-1 grid-cols-6 gap-2.5 overflow-hidden ${gridRowsClass}`}
              data-testid="desk-os-chat-grid"
              data-layout-count={visible.length}
            >
              {renderedPanels.map((panel, idx) => {
                const isMax = maximizedId === panel.id;
                const span = isMax ? 6 : placement.colSpans[idx] ?? 2;
                const spanClass = getColSpanClass(span);
                const meta = sourceBadgeMeta(panel.source);
                const bot = panel.botId ? botMap.get(panel.botId) : bots[0];
                const botGates = bot
                  ? gates.filter((g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === bot.id)
                  : [];
                const canPromoteBottom =
                  !isMax && visible.length === 4 && idx < 3;

                return (
                  <section
                    key={panel.id}
                    onPointerDown={() => handleTouchPanel(panel.id)}
                    className={`flex min-h-0 min-w-0 flex-col overflow-hidden rounded-xl border border-white/[0.1] bg-[#0b1120]/92 ${spanClass}`}
                    data-testid={`desk-os-panel-${panel.id}`}
                    data-col-span={span}
                  >
                    {/* Compact Task Chat Header */}
                    <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-white/[0.08] bg-white/[0.02] px-2.5">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span className={`shrink-0 font-mono text-[9.5px] font-semibold ${meta.chip}`}>
                          {meta.label}
                        </span>
                        {panel.jiraKey && (
                          <span className="shrink-0 font-mono text-[10.5px] font-medium text-amber-200/90">
                            {panel.jiraKey}
                          </span>
                        )}
                        <span className="truncate text-xs font-medium text-slate-100">
                          {panel.title}
                        </span>
                        {(panel.openBlockers ?? 0) > 0 && (
                          <span className="shrink-0 font-mono text-[10px] font-semibold tabular-nums text-rose-300">
                            {`${panel.openBlockers}!`}
                          </span>
                        )}
                      </div>

                      <div className="flex shrink-0 items-center gap-0.5">
                        {panel.source !== "ai" && bots.length > 0 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleSwitchPanelToAI(panel);
                            }}
                            title="Chuyển nhanh ngữ cảnh sang AI Agent"
                            className="rounded px-1.5 py-0.5 text-[10px] font-medium text-sky-300 transition-colors hover:bg-sky-500/18 hover:text-sky-100 whitespace-nowrap"
                            data-testid={`desk-os-to-ai-${panel.id}`}
                          >
                            AI →
                          </button>
                        )}
                        {canPromoteBottom && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handlePromoteToWideBottom(panel.id);
                            }}
                            title="Đưa xuống khung rộng hàng dưới"
                            aria-label="Đưa xuống khung rộng hàng dưới"
                            className="flex h-6 w-6 items-center justify-center rounded text-[11px] text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
                          >
                            ↓
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setMaximizedId((prev) => (prev === panel.id ? null : panel.id));
                          }}
                          title={isMax ? "Thu về lưới" : "Phóng to tạm thời"}
                          aria-label={isMax ? "Thu về lưới" : "Phóng to tạm thời"}
                          className="flex h-6 w-6 items-center justify-center rounded text-xs text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
                          data-testid={`desk-os-max-${panel.id}`}
                        >
                          {isMax ? "⤡" : "⤢"}
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleMinimize(panel.id);
                          }}
                          title="Thu gọn kiểu Messenger (−)"
                          aria-label="Thu gọn xuống bong bóng góc phải"
                          className="flex h-6 w-6 items-center justify-center rounded text-sm font-semibold leading-none text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
                          data-testid={`desk-os-min-${panel.id}`}
                        >
                          −
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleClose(panel.id);
                          }}
                          title="Đóng khung chat"
                          aria-label="Đóng khung chat"
                          className="flex h-6 w-6 items-center justify-center rounded text-xs text-slate-400 transition-colors hover:bg-rose-500/20 hover:text-rose-200"
                          data-testid={`desk-os-close-${panel.id}`}
                        >
                          ×
                        </button>
                      </div>
                    </div>

                    {/* Panel Body: Live BA↔DEV Thread or AI SessionPanel */}
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden p-2">
                      {panel.source === "ai" ? (
                        bot ? (
                          <SessionPanel
                            bot={bot}
                            panelMode
                            refreshTrigger={refreshTicks[panel.id] ?? 0}
                            prefillText={aiPrefills[panel.id]?.text}
                            prefillVersion={aiPrefills[panel.id]?.version}
                            onClose={() => handleClose(panel.id)}
                            orgId={orgId}
                            gates={botGates}
                            sentGateIds={sentGateIds}
                            gateDeliveries={gateDeliveries}
                            onResolveGate={onResolveGate}
                            onOpenTicket={onOpenTicket}
                            headerActions={
                              <button
                                type="button"
                                onClick={() =>
                                  setRefreshTicks((prev) => ({
                                    ...prev,
                                    [panel.id]: (prev[panel.id] ?? 0) + 1,
                                  }))
                                }
                                title="Làm mới"
                                className="rounded px-1.5 py-0.5 text-[10px] text-slate-400 hover:bg-white/10 hover:text-white"
                              >
                                ↻
                              </button>
                            }
                          />
                        ) : (
                          <div className="flex h-full items-center justify-center text-xs text-slate-500">
                            AI agent không còn trực tuyến.
                          </div>
                        )
                      ) : (
                        <VRBaDevChatWidgetBody
                          defaultJiraKey={panel.jiraKey}
                          defaultTitle={panel.title}
                          initialThreadId={panel.threadId ?? null}
                          onThreadsLoaded={handleThreadsLoaded}
                          onThreadCreated={(threadId, title, jiraKey) =>
                            handleThreadCreated(panel.id, threadId, title, jiraKey)
                          }
                          onSendContextToCenter={handleSendContextToAI}
                          onSummaryChange={setBaSummary}
                        />
                      )}
                    </div>
                  </section>
                );
              })}
            </div>
          )}
        </main>
      )}

      {/* Facebook Messenger-Style Minimized Chat Bubbles Dock (Bottom-Right) */}
      {minimized.length > 0 && (
        <div
          className="fixed bottom-4 right-4 z-40 flex flex-row-reverse items-end gap-2"
          aria-label="Khay chat thu gọn kiểu Messenger"
          data-testid="desk-os-messenger-dock"
        >
          {minimized.map((panel) => {
            const meta = sourceBadgeMeta(panel.source);
            const label = panel.jiraKey ? `${panel.jiraKey} · ${panel.title}` : panel.title;
            return (
              <div key={panel.id} className="group relative">
                <button
                  type="button"
                  onClick={() => handleRestore(panel.id)}
                  title={`Bung lại: ${label}`}
                  aria-label={`Bung lại ${label}`}
                  className={`flex h-11 w-11 items-center justify-center rounded-full border-2 shadow-xl backdrop-blur-md transition-transform duration-150 hover:scale-105 ${meta.ring}`}
                  data-testid={`desk-os-bubble-${panel.id}`}
                >
                  <span className="font-mono text-[11px] font-bold tracking-tight">
                    {getBubbleInitials(panel)}
                  </span>
                </button>

                {(panel.openBlockers ?? 0) > 0 && (
                  <span className="pointer-events-none absolute -left-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[9px] font-bold tabular-nums text-white shadow">
                    {panel.openBlockers}
                  </span>
                )}

                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleClose(panel.id);
                  }}
                  title="Đóng bong bóng"
                  aria-label={`Đóng ${label}`}
                  className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-slate-900/95 text-[10px] text-slate-300 opacity-0 ring-1 ring-white/20 transition-opacity hover:bg-rose-600 hover:text-white group-hover:opacity-100"
                  data-testid={`desk-os-bubble-close-${panel.id}`}
                >
                  ×
                </button>

                <div className="pointer-events-none absolute bottom-full right-0 mb-2 hidden max-w-[190px] truncate rounded-lg border border-white/15 bg-[#0b1220]/95 px-2.5 py-1 text-[11px] text-slate-100 shadow-xl group-hover:block whitespace-nowrap">
                  {label}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
