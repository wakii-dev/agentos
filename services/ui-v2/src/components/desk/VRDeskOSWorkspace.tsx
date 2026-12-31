import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { fetchOrcaRepos, launchBot, updateTask, type GitCommitItem, type OrcaRepo, type TicketBoardRow, type WatchFinding } from "@/lib/session";
import { GateApproveModal } from "@/components/company/GateApproveModal";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { SessionPanel, type ForwardAiMessagePayload } from "@/components/company/SessionPanel";
import {
  TASK_SPEC_OVERRIDES_EVENT,
  TaskProgressBar,
  computePanelSubtaskProgress,
  loadTaskSpecOverrides,
  parseMarkdownChecklistItems,
  removeMarkdownChecklistItem,
  setTaskSpecOverride,
  toggleMarkdownChecklistItem,
} from "@/components/company/TaskProgressBar";
import { VRBaDevChatWidgetBody, type ExternalTeamPrefill } from "./VRBaDevChatWidgetBody";
import { VRDeskOSHomeScreen } from "./VRDeskOSHomeScreen";
import { deskOsMsgs } from "./deskMessages";
import type { BaDevDeskSummary, BaDevMessage, BaDevThread } from "./vrBaDevSync";
import { formatCountdown, type DeskTodoItem } from "./vrDeskTools";
import type { FocusSoundId } from "./vrFocusAudio";
import type { JiraSyncedIssue } from "./vrJiraSync";
import {
  addTaskPanelSubtask,
  buildGateDiscussionPayload,
  closeTaskChatPanel,
  getColSpanClass,
  getTaskPanelTab,
  linkTaskPanelBot,
  loadHomeDesktopConfig,
  loadTaskChatPanels,
  MAX_VISIBLE_TASK_CHATS,
  minimizeTaskChatPanel,
  openTaskChatPanel,
  partitionTaskChatPanels,
  pickSessionForTaskPanel,
  removeTaskPanelSubtask,
  resolvePanelGateSuggestion,
  restoreTaskChatPanel,
  saveHomeDesktopConfig,
  saveTaskChatPanels,
  setTaskPanelTab,
  toggleTaskPanelSubtask,
  type HomeDesktopConfig,
  type TaskChatPanelItem,
  type TaskChatSource,
  type TaskChatTabId,
} from "./vrTaskChatGrid";
import type { CustomWidgetDefinition } from "./vrWidgets";

export type DeskOSScreen = "work" | "home";

export interface VRDeskOSWorkspaceProps {
  userKey?: string | null;
  displayUserName: string;
  teamMessagesOverride?: Record<string, BaDevMessage[]>;
  orgId?: string;
  clockText: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  findings?: WatchFinding[];
  tickets?: TicketBoardRow[];
  gateWarnMin?: number;
  gateSlaMin?: number;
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
  focusSound?: FocusSoundId;
  focusVolume?: number;
  onChangeFocusSound?: (sound: FocusSoundId) => void;
  onChangeFocusVolume?: (volume: number) => void;
  customWidgetDefs?: CustomWidgetDefinition[];
  onCreateCustomWidgetDef?: (def: CustomWidgetDefinition, mountNow: boolean) => void;
  onUpdateCustomWidgetDef?: (id: string, updater: (prev: CustomWidgetDefinition) => CustomWidgetDefinition) => void;
  onDeleteCustomWidgetDef?: (id: string) => void;
  panels?: TaskChatPanelItem[];
  onChangePanels?: (updater: (prev: TaskChatPanelItem[]) => TaskChatPanelItem[]) => void;
  homeConfig?: HomeDesktopConfig;
  onChangeHomeConfig?: (updater: (prev: HomeDesktopConfig) => HomeDesktopConfig) => void;
  openWidgetPickerSignal?: number;
  externalOpenRequest?: {
    panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">;
    prefill?: string;
    version: number;
  } | null;
  // Quick modal triggers
  onOpenWidgetGallery?: () => void;
  onOpenBulkLauncher: () => void;
  onOpenBriefing: () => void;
  onOpenPalette: () => void;
  onOpenDeskSettings?: () => void;
  onNotify?: (msg: string) => void;
  /** Optional override for initial screen (defaults to "work" if visible chats exist, else "home") */
  initialScreen?: DeskOSScreen;
}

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

function buildDefaultSessionPrompt(panel: TaskChatPanelItem, msgs: BaDevMessage[]): string {
  const header = panel.jiraKey ? `[${panel.jiraKey}] ${panel.title}` : panel.title;
  const resolved = msgs.filter(
    (m) => m.kind === "decision" || (m.kind === "question" && m.resolutionStatus === "resolved"),
  );
  if (resolved.length === 0) {
    return `${header}\nHãy phân tích yêu cầu và đề xuất kế hoạch triển khai.`;
  }
  const summaryLines = resolved.slice(-5).map((m) => {
    if (m.kind === "question") {
      const picked =
        m.selectedOption === "A" && m.optionA
          ? m.optionA
          : m.selectedOption === "B" && m.optionB
            ? m.optionB
            : m.decisionNote || "Đã chốt";
      return `- ${picked}${m.decisionNote ? ` (${m.decisionNote})` : ""}`;
    }
    return `- ${m.body}`;
  });
  return `${header}\n\nDecision Log đã chốt:\n${summaryLines.join("\n")}\n\nHãy triển khai bám sát các quyết định trên.`;
}

export function VRDeskOSWorkspace({
  userKey,
  displayUserName,
  teamMessagesOverride,
  orgId,
  clockText,
  bots,
  gates,
  companyTasks,
  findings = [],
  tickets = [],
  gateWarnMin = 15,
  gateSlaMin = 30,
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
  focusSound = "off",
  focusVolume = 0.3,
  onChangeFocusSound,
  onChangeFocusVolume,
  customWidgetDefs,
  onCreateCustomWidgetDef,
  onUpdateCustomWidgetDef,
  onDeleteCustomWidgetDef,
  panels: controlledPanels,
  onChangePanels: onControlledPanelsChange,
  homeConfig: controlledHomeConfig,
  onChangeHomeConfig: onControlledHomeConfigChange,
  openWidgetPickerSignal = 0,
  externalOpenRequest = null,
  onOpenWidgetGallery,
  onOpenBulkLauncher,
  onOpenBriefing,
  onOpenPalette,
  onOpenDeskSettings,
  onNotify,
  initialScreen,
}: VRDeskOSWorkspaceProps) {
  useLocale();
  const [localPanels, setLocalPanels] = useState<TaskChatPanelItem[]>(() => loadTaskChatPanels(userKey));
  const panels = controlledPanels ?? localPanels;
  const setPanels = useCallback(
    (updater: (prev: TaskChatPanelItem[]) => TaskChatPanelItem[]) => {
      if (onControlledPanelsChange) {
        onControlledPanelsChange(updater);
      } else {
        setLocalPanels(updater);
      }
    },
    [onControlledPanelsChange],
  );
  const [screen, setScreen] = useState<DeskOSScreen>(
    () => initialScreen ?? (panels.some((p) => !p.minimized) ? "work" : "home"),
  );
  const [localHomeConfig, setLocalHomeConfig] = useState<HomeDesktopConfig>(() => loadHomeDesktopConfig(userKey));
  const [localCustomDefs, setLocalCustomDefs] = useState<CustomWidgetDefinition[]>([]);
  const [maximizedId, setMaximizedId] = useState<string | null>(null);
  const [activeMobilePanelId, setActiveMobilePanelId] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [selectedBotId, setSelectedBotId] = useState<string>(bots[0]?.id ?? "");
  const [baSummary, setBaSummary] = useState<BaDevDeskSummary>({
    threadCount: 0,
    openBlockers: 0,
    decisionCount: 0,
  });
  const [knownThreads, setKnownThreads] = useState<BaDevThread[]>([]);
  const [teamMessagesByThread, setTeamMessagesByThread] = useState<Record<string, BaDevMessage[]>>({});
  const [dismissedGateSuggestions, setDismissedGateSuggestions] = useState<Record<string, string>>({});
  const [splitPanelIds, setSplitPanelIds] = useState<Record<string, boolean>>({});
  const [orcaRepos, setOrcaRepos] = useState<OrcaRepo[]>([]);
  const [sessionModal, setSessionModal] = useState<{
    panelId: string;
    botId: string;
    repoPath: string;
    prompt: string;
    busy: boolean;
    error: string;
  } | null>(null);
  const [gateApprovalModal, setGateApprovalModal] = useState<{
    panelId: string;
    gate: PendingGate;
    resolution: string;
    note: string;
    baDecisionSummary: string;
    repoPath?: string;
  } | null>(null);
  const [aiPrefills, setAiPrefills] = useState<Record<string, { text: string; version: number }>>({});
  const [teamPrefills, setTeamPrefills] = useState<Record<string, ExternalTeamPrefill>>({});
  const [refreshTicks, setRefreshTicks] = useState<Record<string, number>>({});
  const [sessionTasksByBot, setSessionTasksByBot] = useState<Record<string, BotTask[]>>({});
  const [taskSpecOverrides, setTaskSpecOverrides] = useState<Record<string, string>>(() => loadTaskSpecOverrides());
  const [subtaskOpenPanels, setSubtaskOpenPanels] = useState<Record<string, boolean>>({});
  const [subtaskDrafts, setSubtaskDrafts] = useState<Record<string, string>>({});
  const addMenuRef = useRef<HTMLDivElement>(null);

  const effectiveCustomDefs = customWidgetDefs ?? localCustomDefs;
  const effectiveHomeConfig = controlledHomeConfig ?? localHomeConfig;
  const handleHomeConfigChange = useCallback(
    (updater: (prev: HomeDesktopConfig) => HomeDesktopConfig) => {
      if (onControlledHomeConfigChange) {
        onControlledHomeConfigChange(updater);
      } else {
        setLocalHomeConfig(updater);
      }
    },
    [onControlledHomeConfigChange],
  );
  const botMap = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);

  useEffect(() => {
    if (!controlledPanels) {
      saveTaskChatPanels(userKey, localPanels);
    }
  }, [controlledPanels, localPanels, userKey]);

  useEffect(() => {
    if (!controlledHomeConfig) {
      saveHomeDesktopConfig(userKey, localHomeConfig);
    }
  }, [controlledHomeConfig, localHomeConfig, userKey]);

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

  const { visible, minimized, placement } = useMemo(
    () => partitionTaskChatPanels(panels),
    [panels],
  );

  const effectiveMobilePanelId = useMemo(() => {
    if (maximizedId && visible.some((p) => p.id === maximizedId)) return maximizedId;
    if (activeMobilePanelId && visible.some((p) => p.id === activeMobilePanelId)) return activeMobilePanelId;
    return visible[0]?.id ?? null;
  }, [activeMobilePanelId, maximizedId, visible]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inField = Boolean(
        target &&
          (target.tagName === "INPUT" ||
            target.tagName === "TEXTAREA" ||
            target.tagName === "SELECT" ||
            target.isContentEditable),
      );
      if (e.key === "Escape") {
        if (gateApprovalModal) {
          return;
        }
        if (sessionModal) {
          setSessionModal(null);
        } else if (addOpen) {
          setAddOpen(false);
        } else if (maximizedId) {
          setMaximizedId(null);
        }
        return;
      }
      if (!inField && e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
        const match = /^Digit([1-6])$/.exec(e.code) || /^([1-6])$/.exec(e.key);
        if (match) {
          const slotIndex = Number(match[1]) - 1;
          const targetPanel = visible[slotIndex];
          if (targetPanel) {
            e.preventDefault();
            setScreen("work");
            setPanels((prev) =>
              prev.map((p) => (p.id === targetPanel.id ? { ...p, lastActiveAt: Date.now() } : p)),
            );
            setMaximizedId((prev) => (prev === targetPanel.id ? null : targetPanel.id));
          }
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [addOpen, gateApprovalModal, maximizedId, sessionModal, setPanels, visible]);

  useEffect(() => {
    const onOverridesSync = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, string> | undefined>).detail;
      setTaskSpecOverrides(detail ?? loadTaskSpecOverrides());
    };
    window.addEventListener(TASK_SPEC_OVERRIDES_EVENT, onOverridesSync);
    return () => window.removeEventListener(TASK_SPEC_OVERRIDES_EVENT, onOverridesSync);
  }, []);

  const handleToggleLinkedTaskChecklist = useCallback(
    (botId: string | undefined, task: BotTask, itemIndex: number) => {
      const nextSpec = toggleMarkdownChecklistItem(task.spec || "", itemIndex);
      setTaskSpecOverrides(setTaskSpecOverride(task.taskId, nextSpec));
      if (botId) {
        setSessionTasksByBot((prev) => {
          const cur = prev[botId];
          if (!cur) return prev;
          return {
            ...prev,
            [botId]: cur.map((tk) => (tk.taskId === task.taskId ? { ...tk, spec: nextSpec } : tk)),
          };
        });
      }
      if (
        (task.status === "ready" || task.status === "pending" || task.status === "blocked" || task.status === "waiting") &&
        typeof updateTask === "function"
      ) {
        void updateTask(task.taskId, { spec: nextSpec }).catch(() => undefined);
      }
    },
    [],
  );

  const handleRemoveLinkedTaskChecklist = useCallback(
    (botId: string | undefined, task: BotTask, itemIndex: number) => {
      const nextSpec = removeMarkdownChecklistItem(task.spec || "", itemIndex);
      setTaskSpecOverrides(setTaskSpecOverride(task.taskId, nextSpec));
      if (botId) {
        setSessionTasksByBot((prev) => {
          const cur = prev[botId];
          if (!cur) return prev;
          return {
            ...prev,
            [botId]: cur.map((tk) => (tk.taskId === task.taskId ? { ...tk, spec: nextSpec } : tk)),
          };
        });
      }
      if (
        (task.status === "ready" || task.status === "pending" || task.status === "blocked" || task.status === "waiting") &&
        typeof updateTask === "function"
      ) {
        void updateTask(task.taskId, { spec: nextSpec }).catch(() => undefined);
      }
    },
    [],
  );

  const getPanelTaskState = useCallback(
    (panel: TaskChatPanelItem) => {
      const bot = panel.botId ? botMap.get(panel.botId) : bots[0];
      const liveBotTasks = bot ? sessionTasksByBot[bot.id] : undefined;
      const rawPanelTasks =
        liveBotTasks ?? (bot ? companyTasks.filter((tk) => tk.botId === bot.id) : []);
      const panelTasks = rawPanelTasks.map((tk) =>
        taskSpecOverrides[tk.taskId] !== undefined ? { ...tk, spec: taskSpecOverrides[tk.taskId] } : tk,
      );
      const rawActive = bot?.activeTask ?? panelTasks[0];
      const activeTask =
        rawActive && taskSpecOverrides[rawActive.taskId] !== undefined
          ? { ...rawActive, spec: taskSpecOverrides[rawActive.taskId] }
          : rawActive;
      const taskTitle =
        activeTask?.title?.trim() ||
        (panel.source !== "ai" ? panel.title.trim() : "");
      const hasTask = Boolean(
        panel.jiraKey?.trim() ||
          panel.threadId?.trim() ||
          activeTask ||
          panelTasks.length > 0,
      );
      return { bot, panelTasks, activeTask, taskTitle, hasTask };
    },
    [botMap, bots, companyTasks, sessionTasksByBot, taskSpecOverrides],
  );

  // Clear maximized if panel was minimized or closed
  useEffect(() => {
    if (maximizedId && !visible.some((p) => p.id === maximizedId)) {
      setMaximizedId(null);
    }
  }, [maximizedId, visible]);

  const totalOpenBlockers = useMemo(() => {
    const fromPanels = panels.reduce((sum, p) => sum + (p.openBlockers ?? 0), 0);
    return Math.max(baSummary.openBlockers, fromPanels);
  }, [baSummary.openBlockers, panels]);

  const openPanelWithNotice = useCallback(
    (incoming: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">) => {
      setPanels((prev) => {
        const beforeVisible = prev.filter((p) => !p.minimized).map((p) => p.id);
        const next = openTaskChatPanel(prev, incoming, Date.now());
        const afterMin = next.filter((p) => p.minimized && beforeVisible.includes(p.id));
        if (afterMin.length > 0 && afterMin[0].id !== incoming.id) {
          onNotify?.(t(deskOsMsgs.autoMinToast, { title: afterMin[0].title, max: MAX_VISIBLE_TASK_CHATS }));
        }
        return next;
      });
      setScreen("work");
    },
    [onNotify, setPanels],
  );

  useEffect(() => {
    if (!externalOpenRequest || externalOpenRequest.version <= 0) return;
    openPanelWithNotice(externalOpenRequest.panel);
    if (externalOpenRequest.prefill) {
      const targetId = externalOpenRequest.panel.id;
      const prefillText = externalOpenRequest.prefill;
      setAiPrefills((prev) => ({
        ...prev,
        [targetId]: {
          text: prefillText,
          version: (prev[targetId]?.version ?? 0) + 1,
        },
      }));
    }
  }, [externalOpenRequest, openPanelWithNotice]);

  const handleCreateTaskChat = (e: FormEvent) => {
    e.preventDefault();
    const targetBot = botMap.get(selectedBotId) ?? bots[0];
    if (!targetBot) return;
    const baseId = `ai_${targetBot.id}`;
    const alreadyVisible = visible.some((p) => p.id === baseId);
    openPanelWithNotice({
      id: alreadyVisible ? `${baseId}_${Date.now()}` : baseId,
      source: "ai",
      title: targetBot.name,
      botId: targetBot.id,
      activeTab: "ai",
    });
    setAddOpen(false);
  };

  const handleOpenJiraIssue = useCallback(
    (_prompt: string, issue: JiraSyncedIssue) => {
      openPanelWithNotice({
        id: `jira_${issue.key}`,
        source: "jira",
        title: issue.summary || issue.key,
        jiraKey: issue.key,
        botId: bots[0]?.id,
        activeTab: "team",
      });
    },
    [bots, openPanelWithNotice],
  );

  const handleOpenCommitJiraKey = useCallback(
    (jiraKey: string, commit: GitCommitItem) => {
      const normalizedKey = jiraKey.trim().toUpperCase();
      if (!normalizedKey) return;
      const existingPanel = panels.find((p) => p.jiraKey?.toUpperCase() === normalizedKey);
      const matchedThread = knownThreads.find((th) => th.jiraKey?.toUpperCase() === normalizedKey);
      const matchedBot =
        (existingPanel?.botId ? botMap.get(existingPanel.botId) : undefined) ??
        bots.find((b) => {
          const hay = `${b.activeTask?.title ?? ""} ${b.repo ?? ""}`.toLowerCase();
          return hay.includes(normalizedKey.toLowerCase());
        }) ??
        bots[0];
      openPanelWithNotice({
        id: existingPanel?.id ?? `jira_${normalizedKey}`,
        source: existingPanel?.source ?? "jira",
        title: existingPanel?.title || matchedThread?.title || commit.subject,
        jiraKey: normalizedKey,
        threadId: existingPanel?.threadId ?? matchedThread?.id,
        botId: matchedBot?.id,
        activeTab: existingPanel?.activeTab ?? "team",
        openBlockers: existingPanel?.openBlockers ?? matchedThread?.openBlockerCount ?? 0,
      });
      onNotify?.(t(deskOsMsgs.gitOpenedJiraToast, { key: normalizedKey }));
    },
    [botMap, bots, knownThreads, onNotify, openPanelWithNotice, panels],
  );

  const handleSelectPanelTab = useCallback(
    (panelId: string, tab: TaskChatTabId) => {
      if (tab === "team") {
        const target = panels.find((p) => p.id === panelId);
        if (target && !getPanelTaskState(target).hasTask) {
          onNotify?.(t(deskOsMsgs.baRequiresTaskToast));
          return;
        }
      }
      setSplitPanelIds((prev) => (prev[panelId] ? { ...prev, [panelId]: false } : prev));
      setPanels((prev) => {
        let next = setTaskPanelTab(prev, panelId, tab, Date.now());
        if (tab === "ai" && bots[0]?.id) {
          const target = next.find((p) => p.id === panelId);
          if (target && !target.botId) {
            next = linkTaskPanelBot(next, panelId, bots[0].id);
          }
        }
        return next;
      });
    },
    [bots, getPanelTaskState, onNotify, panels, setPanels],
  );

  const handleOpenBaFromBot = useCallback(
    (panelId: string) => {
      const target = panels.find((p) => p.id === panelId);
      if (!target) return;
      const { bot, taskTitle, hasTask } = getPanelTaskState(target);
      if (!hasTask) {
        onNotify?.(t(deskOsMsgs.baRequiresTaskToast));
        return;
      }
      setPanels((prev) => {
        const withTitle =
          taskTitle && bot && target.title === bot.name
            ? prev.map((p) => (p.id === panelId ? { ...p, title: taskTitle } : p))
            : prev;
        return setTaskPanelTab(withTitle, panelId, "team", Date.now());
      });
    },
    [getPanelTaskState, onNotify, panels, setPanels],
  );

  const handleToggleSplitView = useCallback(
    (panelId: string) => {
      const currentlySplit = Boolean(splitPanelIds[panelId]);
      if (!currentlySplit) {
        const target = panels.find((p) => p.id === panelId);
        if (target && !getPanelTaskState(target).hasTask) {
          onNotify?.(t(deskOsMsgs.baRequiresTaskToast));
          return;
        }
      }
      setSplitPanelIds((prev) => {
        const nextVal = !prev[panelId];
        if (nextVal && bots[0]?.id) {
          setPanels((cur) => {
            const target = cur.find((p) => p.id === panelId);
            if (target && !target.botId) {
              return linkTaskPanelBot(cur, panelId, bots[0].id);
            }
            return cur;
          });
        }
        return { ...prev, [panelId]: nextVal };
      });
    },
    [bots, getPanelTaskState, onNotify, panels, setPanels, splitPanelIds],
  );

  const handleSelectPanelBot = useCallback((panelId: string, botId: string) => {
    setPanels((prev) => linkTaskPanelBot(prev, panelId, botId || undefined));
  }, [setPanels]);

  const handleForwardTeamToAi = useCallback(
    (panelId: string, prompt: string) => {
      const panel = panels.find((p) => p.id === panelId);
      const targetBot = (panel?.botId ? botMap.get(panel.botId) : undefined) ?? bots[0];
      if (!targetBot) {
        onNotify?.(t(deskOsMsgs.noAiReadyToast));
        return;
      }
      const isSplit = Boolean(splitPanelIds[panelId]);
      setPanels((prev) => {
        const linked = panel?.botId === targetBot.id ? prev : linkTaskPanelBot(prev, panelId, targetBot.id);
        return isSplit ? linked : setTaskPanelTab(linked, panelId, "ai", Date.now());
      });
      setAiPrefills((prev) => ({
        ...prev,
        [panelId]: {
          text: prompt,
          version: (prev[panelId]?.version ?? 0) + 1,
        },
      }));
      onNotify?.(t(deskOsMsgs.forwardTeamAiToast, { name: targetBot.name }));
    },
    [botMap, bots, onNotify, panels, setPanels, splitPanelIds],
  );

  const handleForwardAiToTeam = useCallback(
    (panelId: string, payload: ForwardAiMessagePayload) => {
      const target = panels.find((p) => p.id === panelId);
      if (target && !getPanelTaskState(target).hasTask) {
        onNotify?.(t(deskOsMsgs.baRequiresTaskToast));
        return;
      }
      const isSplit = Boolean(splitPanelIds[panelId]);
      if (!isSplit) {
        setPanels((prev) => setTaskPanelTab(prev, panelId, "team", Date.now()));
      }
      setTeamPrefills((prev) => ({
        ...prev,
        [panelId]: {
          version: (prev[panelId]?.version ?? 0) + 1,
          kind: payload.kind,
          body: payload.body,
          severity: payload.severity,
          optionA: payload.optionA,
          optionB: payload.optionB,
          suggestedTitle: payload.suggestedTitle,
        },
      }));
      onNotify?.(t(deskOsMsgs.forwardAiTeamToast));
    },
    [getPanelTaskState, onNotify, panels, setPanels, splitPanelIds],
  );

  const handleForwardGateToBa = useCallback(
    (panelId: string, gate: PendingGate) => {
      const payload = buildGateDiscussionPayload(gate);
      const isSplit = Boolean(splitPanelIds[panelId]);
      setPanels((prev) => {
        const withGate = prev.map((p) =>
          p.id === panelId
            ? {
                ...p,
                linkedGateId: gate.gateId,
                linkedGateQuestion: gate.question,
                linkedGateQuestionId: undefined,
              }
            : p,
        );
        return isSplit ? withGate : setTaskPanelTab(withGate, panelId, "team", Date.now());
      });
      setTeamPrefills((prev) => ({
        ...prev,
        [panelId]: {
          version: (prev[panelId]?.version ?? 0) + 1,
          kind: payload.kind,
          severity: payload.severity,
          body: payload.text,
          optionA: payload.optionA,
          optionB: payload.optionB,
          suggestedTitle: payload.suggestedTitle,
          suggestedJiraKey: payload.suggestedJiraKey,
        },
      }));
      onNotify?.(t(deskOsMsgs.forwardGateBaToast));
    },
    [onNotify, setPanels, splitPanelIds],
  );

  const handleMessagesLoaded = useCallback((threadId: string, list: BaDevMessage[]) => {
    setTeamMessagesByThread((prev) => (prev[threadId] === list ? prev : { ...prev, [threadId]: list }));
  }, []);

  const handleBotTasksUpdated = useCallback((botId: string, list: BotTask[]) => {
    setSessionTasksByBot((prev) => {
      const existing = prev[botId];
      if (
        existing &&
        existing.length === list.length &&
        existing.every(
          (item, i) =>
            item.taskId === list[i]?.taskId &&
            item.status === list[i]?.status &&
            item.title === list[i]?.title &&
            item.spec === list[i]?.spec,
        )
      ) {
        return prev;
      }
      return { ...prev, [botId]: list };
    });
  }, []);

  const handleQuestionSubmitted = useCallback(
    (panelId: string, thread: BaDevThread, msgId: string, body: string) => {
      setPanels((prev) =>
        prev.map((p) => {
          if (p.id !== panelId) return p;
          const shouldLink =
            Boolean(p.linkedGateId) && (!p.linkedGateQuestionId || body.includes(p.linkedGateId!));
          if (!shouldLink && p.threadId === thread.id) return p;
          return {
            ...p,
            threadId: thread.id,
            ...(shouldLink ? { linkedGateQuestionId: msgId } : {}),
          };
        }),
      );
    },
    [setPanels],
  );

  const handleConfirmGateSuggestion = useCallback(
    async (panelId: string, gate: PendingGate, resolution: string, note?: string) => {
      try {
        await onResolveGate(gate, resolution, note);
        setPanels((prev) =>
          prev.map((p) =>
            p.id === panelId && p.linkedGateId === gate.gateId
              ? {
                  ...p,
                  linkedGateId: undefined,
                  linkedGateQuestionId: undefined,
                  linkedGateQuestion: undefined,
                }
              : p,
          ),
        );
        setGateApprovalModal(null);
        onNotify?.(t(deskOsMsgs.gateConfirmedToast));
      } catch (err) {
        const error = err instanceof Error ? err.message : String(err);
        onNotify?.(t(deskOsMsgs.gateConfirmErrToast, { error }));
        throw err;
      }
    },
    [onNotify, onResolveGate, setPanels],
  );

  const handleOpenSessionLaunchModal = useCallback(
    (panel: TaskChatPanelItem, botId?: string) => {
      const targetBotId = botId || panel.botId || bots[0]?.id || "";
      const targetBot = targetBotId ? botMap.get(targetBotId) : bots[0];
      const msgs = panel.threadId
        ? (teamMessagesOverride?.[panel.threadId] ?? teamMessagesByThread[panel.threadId] ?? [])
        : [];
      setSessionModal({
        panelId: panel.id,
        botId: targetBotId,
        repoPath: targetBot?.repo || "",
        prompt: buildDefaultSessionPrompt(panel, msgs),
        busy: false,
        error: "",
      });
      if (typeof fetchOrcaRepos === "function") {
        void fetchOrcaRepos()
          .then((repos) => {
            if (Array.isArray(repos)) {
              setOrcaRepos(repos);
            }
          })
          .catch(() => {
            /* ignore unavailable repo listing */
          });
      }
    },
    [botMap, bots, teamMessagesByThread, teamMessagesOverride],
  );

  const handleSubmitSessionLaunch = useCallback(
    async (e: FormEvent) => {
      e.preventDefault();
      if (!sessionModal || !sessionModal.botId) return;
      const chosenBot = botMap.get(sessionModal.botId);
      const agentName = chosenBot?.sessions?.find((s) => s.agent)?.agent || chosenBot?.id || sessionModal.botId;
      const selectedRepo = orcaRepos.find((r) => r.path === sessionModal.repoPath);
      const env = selectedRepo?.environment || selectedRepo?._env || chosenBot?.environment || undefined;
      const trimmedRepo = sessionModal.repoPath.trim();
      const worktree = trimmedRepo
        ? trimmedRepo.startsWith("/")
          ? `path:${trimmedRepo}`
          : trimmedRepo
        : undefined;
      const trimmedPrompt = sessionModal.prompt.trim();

      setSessionModal((prev) => (prev ? { ...prev, busy: true, error: "" } : null));
      try {
        const res = (await launchBot({
          agent: agentName,
          ...(worktree ? { worktree } : {}),
          ...(env ? { environment: env } : {}),
          ...(trimmedPrompt ? { prompt: trimmedPrompt } : {}),
        })) as { id?: string; orcaSessionId?: string } | null;
        const newSessionId = res?.orcaSessionId || res?.id;
        setPanels((prev) =>
          prev.map((p) =>
            p.id === sessionModal.panelId
              ? {
                  ...p,
                  botId: sessionModal.botId,
                  ...(newSessionId ? { sessionId: newSessionId } : {}),
                }
              : p,
          ),
        );
        onNotify?.(t(deskOsMsgs.sessionLaunchedToast, { bot: chosenBot?.name || agentName }));
        setSessionModal(null);
      } catch (err) {
        const error = err instanceof Error ? err.message : String(err);
        setSessionModal((prev) => (prev ? { ...prev, busy: false, error } : null));
        onNotify?.(t(deskOsMsgs.sessionLaunchErrToast, { error }));
      }
    },
    [botMap, onNotify, orcaRepos, sessionModal, setPanels],
  );

  const handleMinimize = useCallback(
    (id: string) => {
      setPanels((prev) => minimizeTaskChatPanel(prev, id));
      setMaximizedId((prev) => (prev === id ? null : prev));
    },
    [setPanels],
  );

  const handleRestore = useCallback(
    (id: string) => {
      setPanels((prev) => {
        const beforeVisible = prev.filter((p) => !p.minimized).map((p) => p.id);
        const next = restoreTaskChatPanel(prev, id, Date.now());
        const autoMin = next.find((p) => p.minimized && beforeVisible.includes(p.id));
        if (autoMin && autoMin.id !== id) {
          onNotify?.(t(deskOsMsgs.autoMinRestoreToast, { title: autoMin.title }));
        }
        return next;
      });
      setScreen("work");
    },
    [onNotify, setPanels],
  );

  const handleClose = useCallback(
    (id: string) => {
      setPanels((prev) => closeTaskChatPanel(prev, id));
      setMaximizedId((prev) => (prev === id ? null : prev));
    },
    [setPanels],
  );

  const handlePromoteToWideBottom = useCallback(
    (id: string) => {
      setPanels((prev) => {
        const target = prev.find((p) => p.id === id);
        if (!target) return prev;
        const others = prev.filter((p) => p.id !== id);
        return [...others, { ...target, lastActiveAt: Date.now() }];
      });
    },
    [setPanels],
  );

  const handleTouchPanel = useCallback(
    (id: string) => {
      setPanels((prev) =>
        prev.map((p) => (p.id === id ? { ...p, lastActiveAt: Date.now() } : p)),
      );
    },
    [setPanels],
  );

  const handleThreadsLoaded = useCallback(
    (list: BaDevThread[]) => {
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
    },
    [setPanels],
  );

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
    [setPanels],
  );

  const handleCreateCustomDef = useCallback(
    (def: CustomWidgetDefinition, mountNow: boolean) => {
      if (onCreateCustomWidgetDef) {
        onCreateCustomWidgetDef(def, mountNow);
      } else {
        setLocalCustomDefs((prev) => [def, ...prev]);
      }
    },
    [onCreateCustomWidgetDef],
  );

  const handleUpdateCustomDef = useCallback(
    (id: string, updater: (prev: CustomWidgetDefinition) => CustomWidgetDefinition) => {
      if (onUpdateCustomWidgetDef) {
        onUpdateCustomWidgetDef(id, updater);
      } else {
        setLocalCustomDefs((prev) => prev.map((d) => (d.id === id ? updater(d) : d)));
      }
    },
    [onUpdateCustomWidgetDef],
  );

  const handleDeleteCustomDef = useCallback(
    (id: string) => {
      if (onDeleteCustomWidgetDef) {
        onDeleteCustomWidgetDef(id);
      } else {
        setLocalCustomDefs((prev) => prev.filter((d) => d.id !== id));
      }
    },
    [onDeleteCustomWidgetDef],
  );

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
      {/* Cohesive 2-Zone Workspace Sub-Header */}
      <header className="relative z-30 flex h-12 shrink-0 items-center justify-between gap-4 border-b border-white/[0.08] bg-[#080d1a]/95 px-4 backdrop-blur-md">
        {/* Left Zone: Screen Switcher + Clean Unboxed Context Readout */}
        <div className="flex min-w-0 items-center gap-3">
          <div
            className="inline-flex items-center rounded-lg border border-white/[0.08] bg-white/[0.04] p-0.5"
            role="tablist"
            aria-label={t(deskOsMsgs.switchAria)}
          >
            <button
              type="button"
              role="tab"
              aria-selected={screen === "work"}
              onClick={() => setScreen("work")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                screen === "work"
                  ? "bg-white/[0.14] text-white shadow-sm"
                  : "text-slate-400 hover:text-slate-100"
              }`}
              data-testid="desk-os-tab-work"
            >
              <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true" className="shrink-0 opacity-85">
                <rect x="2" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4" />
                <rect x="9" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4" />
                <rect x="2" y="9" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4" />
                <rect x="9" y="9" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.4" />
              </svg>
              <span>{t(deskOsMsgs.tabWork)}</span>
              <span className="font-mono text-[10.5px] tabular-nums opacity-75">
                {`${visible.length}/${MAX_VISIBLE_TASK_CHATS}`}
              </span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={screen === "home"}
              onClick={() => setScreen("home")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                screen === "home"
                  ? "bg-white/[0.14] text-white shadow-sm"
                  : "text-slate-400 hover:text-slate-100"
              }`}
              data-testid="desk-os-tab-home"
            >
              <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true" className="shrink-0 opacity-85">
                <path d="M2.5 7.25L8 2.5L13.5 7.25V13.5H9.75V9.5H6.25V13.5H2.5V7.25Z" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
              </svg>
              <span>{t(deskOsMsgs.tabHome)}</span>
              {(totalOpenBlockers > 0 || gates.length > 0) && (
                <span className="font-mono text-[10.5px] font-semibold tabular-nums text-amber-300">
                  {totalOpenBlockers + gates.length}
                </span>
              )}
            </button>
          </div>

          {screen === "work" && (
            <>
              <span className="hidden h-4 w-px bg-white/[0.08] md:block" aria-hidden="true" />
              <div className="hidden min-w-0 items-center gap-2 text-xs text-slate-400 md:flex">
                <span
                  className="font-mono text-[11px] tabular-nums text-slate-300 whitespace-nowrap"
                  data-testid="desk-os-grid-label"
                >
                  {maximizedId ? t(deskOsMsgs.maximized) : placement.label}
                </span>
                {gates.length > 0 && (
                  <>
                    <span className="text-slate-600" aria-hidden="true">{"·"}</span>
                    <span className="font-mono text-[11px] tabular-nums text-amber-300/90 whitespace-nowrap">
                      {t(deskOsMsgs.headerGatesCount, { n: gates.length })}
                    </span>
                  </>
                )}
              </div>
            </>
          )}
        </div>

        {/* Right Zone: Active Timer, Compact Utilities & Primary Task Chat CTA */}
        <div className="flex shrink-0 items-center gap-2">
          {timerRunning && (
            <button
              type="button"
              onClick={() => setScreen("home")}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-sky-400/30 bg-sky-500/12 px-2.5 font-mono text-[11px] tabular-nums text-sky-200 whitespace-nowrap transition-colors hover:bg-sky-500/22"
            >
              <svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                <circle cx="8" cy="8" r="5.5" stroke="currentColor" strokeWidth="1.4" />
                <path d="M8 5V8.25L10.25 9.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
              </svg>
              <span>{formatCountdown(timerSeconds)}</span>
            </button>
          )}

          <button
            type="button"
            onClick={onOpenPalette}
            title={t(deskOsMsgs.searchTitle)}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-slate-300 whitespace-nowrap transition-colors hover:bg-white/[0.07] hover:text-white"
          >
            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true" className="opacity-80">
              <circle cx="7" cy="7" r="4.5" stroke="currentColor" strokeWidth="1.4" />
              <path d="M10.5 10.5L13.5 13.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            </svg>
            <span className="hidden sm:inline">{t(deskOsMsgs.searchBtn)}</span>
          </button>

          {onOpenDeskSettings && (
            <button
              type="button"
              onClick={onOpenDeskSettings}
              title={t(deskOsMsgs.settingsBtn)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-slate-300 whitespace-nowrap transition-colors hover:bg-white/[0.07] hover:text-white"
            >
              <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true" className="opacity-80">
                <path d="M2.5 4.5H13.5M2.5 8H13.5M2.5 11.5H13.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
                <circle cx="5.5" cy="4.5" r="1.4" fill="#080d1a" stroke="currentColor" strokeWidth="1.3" />
                <circle cx="10.5" cy="8" r="1.4" fill="#080d1a" stroke="currentColor" strokeWidth="1.3" />
                <circle cx="6.5" cy="11.5" r="1.4" fill="#080d1a" stroke="currentColor" strokeWidth="1.3" />
              </svg>
              <span className="hidden lg:inline">{t(deskOsMsgs.settingsBtn)}</span>
            </button>
          )}

          <span className="h-4 w-px bg-white/[0.08]" aria-hidden="true" />

          <div ref={addMenuRef} className="relative">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setAddOpen((v) => !v);
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-sky-500 px-3 text-xs font-semibold text-slate-950 whitespace-nowrap transition-colors hover:bg-sky-400"
              data-testid="desk-os-add-task-btn"
            >
              <span aria-hidden="true" className="text-sm leading-none">+</span>
              <span>{t(deskOsMsgs.addTaskChat)}</span>
            </button>

            {addOpen && (
              <div
                onClick={(e) => e.stopPropagation()}
                className="absolute right-0 top-full z-40 mt-2 w-72 rounded-xl border border-white/12 bg-[#0d1424] p-3.5 shadow-2xl"
                data-testid="desk-os-add-menu"
              >
                <div className="mb-2.5 space-y-0.5">
                  <div className="text-xs font-semibold text-slate-100">
                    {t(deskOsMsgs.addAiHeading)}
                  </div>
                  <p className="text-[11px] leading-relaxed text-slate-400">
                    {t(deskOsMsgs.addAiHint)}
                  </p>
                </div>

                <form onSubmit={handleCreateTaskChat} className="flex flex-col gap-2">
                  <select
                    value={selectedBotId}
                    onChange={(e) => setSelectedBotId(e.target.value)}
                    data-testid="desk-os-new-bot-select"
                    className="w-full rounded-lg border border-white/10 bg-[#0b1220] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                  >
                    {bots.length === 0 ? (
                      <option value="">{t(deskOsMsgs.noAiOption)}</option>
                    ) : (
                      bots.map((b) => (
                        <option key={b.id} value={b.id}>
                          {`${b.name} · ${b.kind}`}
                        </option>
                      ))
                    )}
                  </select>

                  <button
                    type="submit"
                    disabled={bots.length === 0}
                    className="rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition-colors hover:bg-sky-400 disabled:opacity-45"
                    data-testid="desk-os-create-submit"
                  >
                    {t(deskOsMsgs.openAiFrame)}
                  </button>
                </form>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Content Stage */}
      {screen === "home" ? (
        <VRDeskOSHomeScreen
          displayUserName={displayUserName}
          clockText={clockText}
          bots={bots}
          gates={gates}
          companyTasks={companyTasks}
          findings={findings}
          tickets={tickets}
          gateWarnMin={gateWarnMin}
          gateSlaMin={gateSlaMin}
          onResolveGate={onResolveGate}
          onOpenTicket={onOpenTicket}
          knownThreads={knownThreads}
          visibleChatCount={visible.length}
          totalOpenBlockers={totalOpenBlockers}
          todos={todos}
          onAddTodo={onAddTodo}
          onToggleTodo={onToggleTodo}
          onDeleteTodo={onDeleteTodo}
          onClearDoneTodos={onClearDoneTodos}
          notes={notes}
          onChangeNotes={onChangeNotes}
          timerSeconds={timerSeconds}
          timerRunning={timerRunning}
          timerDurationMin={timerDurationMin}
          onSelectTimerDuration={onSelectTimerDuration}
          onToggleTimer={onToggleTimer}
          onResetTimer={onResetTimer}
          focusSound={focusSound}
          focusVolume={focusVolume}
          onChangeFocusSound={onChangeFocusSound}
          onChangeFocusVolume={onChangeFocusVolume}
          customWidgetDefs={effectiveCustomDefs}
          onCreateCustomWidgetDef={handleCreateCustomDef}
          onUpdateCustomWidgetDef={handleUpdateCustomDef}
          onDeleteCustomWidgetDef={handleDeleteCustomDef}
          homeConfig={effectiveHomeConfig}
          onChangeHomeConfig={handleHomeConfigChange}
          openWidgetPickerSignal={openWidgetPickerSignal}
          onOpenJiraIssue={handleOpenJiraIssue}
          onOpenCommitJiraKey={handleOpenCommitJiraKey}
          onOpenAiChat={(bot) =>
            openPanelWithNotice({
              id: `ai_${bot.id}`,
              source: "ai",
              title: bot.name,
              botId: bot.id,
              activeTab: "ai",
            })
          }
          onOpenThreadChat={(th) =>
            openPanelWithNotice({
              id: th.jiraKey ? `jira_${th.jiraKey}` : `th_${th.id}`,
              source: th.jiraKey ? "jira" : "firebase",
              title: th.title,
              jiraKey: th.jiraKey || undefined,
              threadId: th.id,
              botId: bots[0]?.id,
              activeTab: "team",
              openBlockers: th.openBlockerCount ?? 0,
            })
          }
          onOpenWorkScreen={() => setScreen("work")}
          onOpenWidgetGallery={onOpenWidgetGallery}
          onOpenBulkLauncher={onOpenBulkLauncher}
          onOpenBriefing={onOpenBriefing}
          onNotify={onNotify}
        />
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
                  {t(deskOsMsgs.emptyTitle)}
                </h2>
                <p className="text-xs leading-relaxed text-slate-400">
                  {t(deskOsMsgs.emptyDesc)}
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2">
                {bots.length > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      openPanelWithNotice({
                        id: `ai_${bots[0].id}`,
                        source: "ai",
                        title: bots[0].name,
                        botId: bots[0].id,
                        activeTab: "ai",
                      })
                    }
                    className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3.5 py-2 text-xs font-medium text-white hover:bg-sky-500/30"
                    data-testid="desk-os-empty-open-ai"
                  >
                    {t(deskOsMsgs.emptyOpenAi, { name: bots[0].name })}
                  </button>
                )}
                {minimized.length > 0 && (
                  <button
                    type="button"
                    onClick={() => handleRestore(minimized[0].id)}
                    className="rounded-lg border border-sky-400/35 bg-sky-500/12 px-3.5 py-2 text-xs font-medium text-sky-100 hover:bg-sky-500/24"
                    data-testid="desk-os-empty-restore-minimized"
                  >
                    {t(deskOsMsgs.emptyRestoreMin, { n: minimized.length })}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setScreen("home")}
                  className="rounded-lg border border-white/14 bg-transparent px-3.5 py-2 text-xs font-medium text-slate-300 hover:bg-white/[0.06] hover:text-white"
                >
                  {t(deskOsMsgs.emptyPickHome)}
                </button>
              </div>
            </div>
          ) : (
            <>
              {/* Mobile horizontal tab switcher (< md): shows one full-width chat at a time */}
              {visible.length > 1 && (
                <div
                  role="tablist"
                  aria-label={t(deskOsMsgs.mobileTabsAria)}
                  data-testid="desk-os-mobile-panel-tabs"
                  className="mb-2 flex shrink-0 items-center gap-1.5 overflow-x-auto pb-0.5 md:hidden"
                >
                  {visible.map((panel) => {
                    const isActive = panel.id === effectiveMobilePanelId;
                    const meta = sourceBadgeMeta(panel.source);
                    return (
                      <button
                        key={panel.id}
                        type="button"
                        role="tab"
                        aria-selected={isActive}
                        onClick={() => setActiveMobilePanelId(panel.id)}
                        data-testid={`desk-os-mobile-tab-${panel.id}`}
                        className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium whitespace-nowrap transition-colors ${
                          isActive
                            ? "border-sky-400/50 bg-sky-500/20 text-white"
                            : "border-white/10 bg-white/[0.04] text-slate-300 hover:bg-white/[0.08]"
                        }`}
                      >
                        <span className={`font-mono text-[9px] font-semibold ${meta.chip}`}>
                          {meta.label}
                        </span>
                        <span className="max-w-[140px] truncate">
                          {panel.jiraKey ? `${panel.jiraKey} · ${panel.title}` : panel.title}
                        </span>
                        {(panel.openBlockers ?? 0) > 0 && (
                          <span className="font-mono text-[9.5px] font-semibold tabular-nums text-rose-300">
                            {panel.openBlockers}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}

              <div
                className={`grid min-h-0 flex-1 grid-cols-6 gap-2.5 overflow-hidden ${gridRowsClass}`}
                data-testid="desk-os-chat-grid"
                data-layout-count={visible.length}
              >
                {renderedPanels.map((panel, idx) => {
                  const isMax = maximizedId === panel.id;
                  const isMobileActive = panel.id === effectiveMobilePanelId;
                  const span = isMax ? 6 : placement.colSpans[idx] ?? 2;
                  const spanClass = getColSpanClass(span);
                  const meta = sourceBadgeMeta(panel.source);
                  const bot = panel.botId ? botMap.get(panel.botId) : bots[0];
                  const botGates = bot
                    ? gates.filter((g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === bot.id)
                    : [];
                  const canPromoteBottom =
                    !isMax && visible.length === 4 && idx < 3;

                  const activeTab = getTaskPanelTab(panel);
                  const canSplit = span >= 3 || isMax;
                  const isSplit = canSplit && Boolean(splitPanelIds[panel.id]);
                  const linkedGate = panel.linkedGateId
                    ? gates.find((g) => g.gateId === panel.linkedGateId)
                    : undefined;
                  const threadMsgs = panel.threadId
                    ? (teamMessagesOverride?.[panel.threadId] ?? teamMessagesByThread[panel.threadId] ?? [])
                    : [];
                  const rawGateSuggestion = linkedGate
                    ? resolvePanelGateSuggestion(linkedGate, threadMsgs, panel.linkedGateQuestionId)
                    : null;
                  const gateSuggestion =
                    rawGateSuggestion &&
                    linkedGate &&
                    dismissedGateSuggestions[`${panel.id}:${linkedGate.gateId}`] !== rawGateSuggestion.messageId
                      ? rawGateSuggestion
                      : null;
                  const panelSessionId = panel.sessionId || (bot ? pickSessionForTaskPanel(bot, panels, panel.id) : undefined);
                  const { panelTasks, activeTask: activeTaskForPanel, taskTitle: taskTitleForPanel, hasTask: hasTaskForBaChat } =
                    getPanelTaskState(panel);
                  const panelSubtasks = panel.subtasks ?? [];
                  const linkedTaskChecklists = panelTasks
                    .map((tk) => ({
                      task: tk,
                      items: parseMarkdownChecklistItems(tk.spec),
                    }))
                    .filter((entry) => entry.items.length > 0);
                  const totalChecklistEntries =
                    panelSubtasks.length +
                    linkedTaskChecklists.reduce((sum, entry) => sum + entry.items.length, 0);
                  const isSubtasksOpen = Boolean(subtaskOpenPanels[panel.id]);
                  const panelProgress = computePanelSubtaskProgress({
                    panelSubtasks,
                    threadMsgs,
                    panelTasks,
                  });

                  const turnStatus = gateSuggestion
                    ? { label: t(deskOsMsgs.turnNeedsApproval), tone: "bg-amber-500/20 text-amber-200 border-amber-400/40" }
                    : (panel.linkedGateId && linkedGate) || (panel.openBlockers ?? 0) > 0
                      ? { label: t(deskOsMsgs.turnWaitingBa), tone: "bg-rose-500/18 text-rose-200 border-rose-400/35" }
                      : botGates.length > 0
                        ? { label: t(deskOsMsgs.turnGatePending), tone: "bg-amber-500/15 text-amber-200 border-amber-400/30" }
                        : bot?.status === "working"
                          ? { label: t(deskOsMsgs.turnAiWorking), tone: "bg-sky-500/15 text-sky-200 border-sky-400/30" }
                          : null;

                  const teamPane = !hasTaskForBaChat ? (
                    <div
                      className="flex h-full flex-col items-center justify-center gap-3 p-4 text-center"
                      data-testid={`desk-os-panel-ba-guard-${panel.id}`}
                    >
                      <div className="max-w-xs space-y-1">
                        <div className="text-xs font-semibold text-slate-100">
                          {t(deskOsMsgs.baNeedsTaskTitle)}
                        </div>
                        <p className="text-[11px] leading-relaxed text-slate-400">
                          {t(deskOsMsgs.baNeedsTaskDesc)}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleSelectPanelTab(panel.id, "ai")}
                        data-testid={`desk-os-back-to-ai-${panel.id}`}
                        className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3 py-1.5 text-[11px] font-medium text-white hover:bg-sky-500/35"
                      >
                        {t(deskOsMsgs.backToAiForTask)}
                      </button>
                    </div>
                  ) : (
                    <VRBaDevChatWidgetBody
                      defaultJiraKey={panel.jiraKey}
                      defaultTitle={taskTitleForPanel || panel.title}
                      initialThreadId={panel.threadId ?? null}
                      externalPrefill={teamPrefills[panel.id] ?? null}
                      onThreadsLoaded={handleThreadsLoaded}
                      onMessagesLoaded={handleMessagesLoaded}
                      onThreadCreated={(threadId, title, jiraKey) =>
                        handleThreadCreated(panel.id, threadId, title, jiraKey)
                      }
                      onQuestionSubmitted={(thread, msgId, body) =>
                        handleQuestionSubmitted(panel.id, thread, msgId, body)
                      }
                      onForwardToAi={(prompt) => handleForwardTeamToAi(panel.id, prompt)}
                      onSendContextToCenter={(prompt) => handleForwardTeamToAi(panel.id, prompt)}
                      onSummaryChange={setBaSummary}
                    />
                  );

                  const aiPane = bot ? (
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                      <div
                        className="mb-1.5 flex shrink-0 items-center justify-between gap-2 rounded-lg border border-white/[0.08] bg-white/[0.03] px-2 py-1"
                        data-testid={`desk-os-panel-ba-bar-${panel.id}`}
                      >
                        <span
                          className="min-w-0 truncate text-[10.5px] text-slate-400"
                          title={hasTaskForBaChat ? (activeTaskForPanel?.title || taskTitleForPanel) : t(deskOsMsgs.openBaChatHint)}
                        >
                          {hasTaskForBaChat
                            ? t(deskOsMsgs.openBaChatTaskContext, {
                                title: panel.jiraKey
                                  ? `${panel.jiraKey} · ${taskTitleForPanel || panel.title}`
                                  : taskTitleForPanel || panel.title,
                              })
                            : t(deskOsMsgs.openBaChatHint)}
                        </span>
                        <button
                          type="button"
                          aria-disabled={!hasTaskForBaChat}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenBaFromBot(panel.id);
                          }}
                          data-testid={`desk-os-panel-open-ba-${panel.id}`}
                          className={`shrink-0 rounded border px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                            hasTaskForBaChat
                              ? "border-violet-400/45 bg-violet-500/20 text-violet-100 hover:bg-violet-500/35"
                              : "cursor-not-allowed border-white/10 bg-white/[0.03] text-slate-500 hover:text-slate-300"
                          }`}
                        >
                          {t(hasTaskForBaChat ? deskOsMsgs.openBaChatBtn : deskOsMsgs.openBaChatLockedBtn)}
                        </button>
                      </div>
                      {gateSuggestion && linkedGate && (
                        <div
                          data-testid={`desk-os-gate-suggestion-${panel.id}-${linkedGate.gateId}`}
                          className="mb-2 flex shrink-0 items-center justify-between gap-2 rounded-lg border border-amber-400/40 bg-amber-500/15 px-2.5 py-1.5 text-xs text-amber-200"
                        >
                          <div className="min-w-0 truncate">
                            <span className="font-semibold text-amber-100">{t(deskOsMsgs.gateBaSuggestion)}</span>
                            <span>{gateSuggestion.decisionSummary}</span>
                          </div>
                          <div className="flex shrink-0 items-center gap-1">
                            <button
                              type="button"
                              onClick={() =>
                                setGateApprovalModal({
                                  panelId: panel.id,
                                  gate: linkedGate,
                                  resolution: gateSuggestion.resolution,
                                  note: gateSuggestion.note ?? "",
                                  baDecisionSummary: gateSuggestion.decisionSummary,
                                  repoPath: bot?.repo,
                                })
                              }
                              data-testid={`desk-os-gate-suggestion-confirm-${panel.id}-${linkedGate.gateId}`}
                              className="rounded bg-amber-400/30 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-amber-400/50"
                            >
                              {t(deskOsMsgs.gateConfirmNow)}
                            </button>
                            <button
                              type="button"
                              aria-label={t(deskOsMsgs.gateDismissAria)}
                              data-testid={`desk-os-gate-suggestion-dismiss-${panel.id}-${linkedGate.gateId}`}
                              onClick={() =>
                                setDismissedGateSuggestions((prev) => ({
                                  ...prev,
                                  [`${panel.id}:${linkedGate.gateId}`]: gateSuggestion.messageId,
                                }))
                              }
                              className="rounded px-1 py-0.5 text-xs text-amber-200/80 hover:bg-white/10 hover:text-white"
                            >
                              {"×"}
                            </button>
                          </div>
                        </div>
                      )}
                      <SessionPanel
                        bot={bot}
                        activeSessionIdOverride={panelSessionId}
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
                        onForwardToTeam={(payload) => handleForwardAiToTeam(panel.id, payload)}
                        onForwardGateToBa={(gate) => handleForwardGateToBa(panel.id, gate)}
                        onTasksUpdated={(list) => handleBotTasksUpdated(bot.id, list)}
                        headerActions={
                          <button
                            type="button"
                            onClick={() =>
                              setRefreshTicks((prev) => ({
                                ...prev,
                                [panel.id]: (prev[panel.id] ?? 0) + 1,
                              }))
                            }
                            title={t(deskOsMsgs.refresh)}
                            className="rounded px-1.5 py-0.5 text-[10px] text-slate-400 hover:bg-white/10 hover:text-white"
                          >
                            {"↻"}
                          </button>
                        }
                      />
                    </div>
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-slate-500">
                      {t(deskOsMsgs.noAiOnline)}
                    </div>
                  );

                  return (
                    <section
                      key={panel.id}
                      onPointerDown={() => handleTouchPanel(panel.id)}
                      className={`${isMobileActive ? "flex" : "hidden md:flex"} min-h-0 min-w-0 flex-col overflow-hidden rounded-xl border border-white/[0.1] bg-[#0b1120]/92 ${spanClass}`}
                      data-testid={`desk-os-panel-${panel.id}`}
                      data-col-span={span}
                      data-active-tab={activeTab}
                      data-split-view={isSplit ? "true" : "false"}
                      data-mobile-active={isMobileActive ? "true" : "false"}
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
                        {turnStatus && (
                          <span
                            data-testid={`desk-os-panel-status-${panel.id}`}
                            className={`hidden shrink-0 rounded border px-1.5 py-0.25 text-[9.5px] font-medium sm:inline ${turnStatus.tone}`}
                          >
                            {turnStatus.label}
                          </span>
                        )}
                        {panelProgress && (
                          <TaskProgressBar
                            completed={panelProgress.completed}
                            total={panelProgress.total}
                            percent={panelProgress.percent}
                            hasFailure={panelProgress.hasFailure}
                            compact
                            testId={`desk-os-panel-progress-${panel.id}`}
                          />
                        )}
                      </div>

                      <div className="flex shrink-0 items-center gap-0.5">
                        {canPromoteBottom && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handlePromoteToWideBottom(panel.id);
                            }}
                            title={t(deskOsMsgs.promoteBottom)}
                            aria-label={t(deskOsMsgs.promoteBottom)}
                            className="flex h-6 w-6 items-center justify-center rounded text-[11px] text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
                          >
                            {"↓"}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setMaximizedId((prev) => (prev === panel.id ? null : panel.id));
                          }}
                          title={t(isMax ? deskOsMsgs.restoreGrid : deskOsMsgs.maximizeTemp)}
                          aria-label={t(isMax ? deskOsMsgs.restoreGrid : deskOsMsgs.maximizeTemp)}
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
                          title={t(deskOsMsgs.minimizeTitle)}
                          aria-label={t(deskOsMsgs.minimizeAria)}
                          className="flex h-6 w-6 items-center justify-center rounded text-sm font-semibold leading-none text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
                          data-testid={`desk-os-min-${panel.id}`}
                        >
                          {"−"}
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleClose(panel.id);
                          }}
                          title={t(deskOsMsgs.closePanel)}
                          aria-label={t(deskOsMsgs.closePanel)}
                          className="flex h-6 w-6 items-center justify-center rounded text-xs text-slate-400 transition-colors hover:bg-rose-500/20 hover:text-rose-200"
                          data-testid={`desk-os-close-${panel.id}`}
                        >
                          {"×"}
                        </button>
                      </div>
                    </div>

                    {/* Two-Tab Task Switcher + optional Split View toggle for wide panels */}
                    <div
                      className="flex shrink-0 items-center justify-between gap-2 border-b border-white/[0.07] bg-white/[0.015] px-2.5 py-1"
                      role="tablist"
                      aria-label={panel.title}
                    >
                      <div className="inline-flex items-center gap-1 rounded-md bg-white/[0.04] p-0.5">
                        <button
                          type="button"
                          role="tab"
                          aria-selected={!isSplit && activeTab === "team"}
                          aria-disabled={!hasTaskForBaChat}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelectPanelTab(panel.id, "team");
                          }}
                          data-testid={`desk-os-panel-tab-team-${panel.id}`}
                          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                            !hasTaskForBaChat
                              ? "cursor-not-allowed text-slate-600"
                              : !isSplit && activeTab === "team"
                                ? "bg-violet-500/28 text-white"
                                : "text-slate-400 hover:text-slate-100"
                          }`}
                        >
                          <span>{t(deskOsMsgs.tabTeam)}</span>
                          {(panel.openBlockers ?? 0) > 0 && (
                            <span className="font-mono text-[9.5px] font-semibold tabular-nums text-rose-300">
                              {panel.openBlockers}
                            </span>
                          )}
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={!isSplit && activeTab === "ai"}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelectPanelTab(panel.id, "ai");
                          }}
                          data-testid={`desk-os-panel-tab-ai-${panel.id}`}
                          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                            !isSplit && activeTab === "ai"
                              ? "bg-sky-500/28 text-white"
                              : "text-slate-400 hover:text-slate-100"
                          }`}
                        >
                          <span>{t(deskOsMsgs.tabAiBot)}</span>
                          {botGates.length > 0 && (
                            <span className="font-mono text-[9.5px] font-semibold tabular-nums text-amber-300">
                              {botGates.length}
                            </span>
                          )}
                        </button>
                        {canSplit && (
                          <button
                            type="button"
                            aria-disabled={!isSplit && !hasTaskForBaChat}
                            onClick={(e) => {
                              e.stopPropagation();
                              handleToggleSplitView(panel.id);
                            }}
                            title={t(isSplit ? deskOsMsgs.splitViewExitTitle : deskOsMsgs.splitViewTitle)}
                            data-testid={`desk-os-panel-split-${panel.id}`}
                            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                              !isSplit && !hasTaskForBaChat
                                ? "cursor-not-allowed text-slate-600"
                                : isSplit
                                  ? "bg-emerald-500/28 text-emerald-100"
                                  : "text-slate-400 hover:text-slate-100"
                            }`}
                          >
                            {t(deskOsMsgs.splitViewBtn)}
                          </button>
                        )}
                      </div>

                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setSubtaskOpenPanels((prev) => ({
                              ...prev,
                              [panel.id]: !prev[panel.id],
                            }));
                          }}
                          data-testid={`desk-os-panel-subtasks-toggle-${panel.id}`}
                          className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap transition-colors ${
                            isSubtasksOpen
                              ? "border-emerald-400/45 bg-emerald-500/20 text-emerald-100"
                              : "border-white/10 bg-white/[0.04] text-slate-300 hover:bg-white/10 hover:text-white"
                          }`}
                        >
                          <span>{t(deskOsMsgs.subtasksToggle)}</span>
                          {panelProgress && (
                            <span className="font-mono text-[9.5px] tabular-nums text-emerald-300">
                              {`${panelProgress.completed}/${panelProgress.total}`}
                            </span>
                          )}
                        </button>
                        {(isSplit || activeTab === "ai") && bots.length > 0 && (
                          <>
                            <select
                              aria-label={t(deskOsMsgs.selectBotAria)}
                              value={bot?.id ?? ""}
                              onChange={(e) => handleSelectPanelBot(panel.id, e.target.value)}
                              onClick={(e) => e.stopPropagation()}
                              data-testid={`desk-os-panel-bot-select-${panel.id}`}
                              className="max-w-[130px] truncate rounded border border-white/10 bg-[#0d1527] px-1.5 py-0.5 text-[10px] text-sky-200 outline-none"
                            >
                              {bots.map((b) => (
                                <option key={b.id} value={b.id}>
                                  {b.name}
                                </option>
                              ))}
                            </select>
                            {bot && (
                              <button
                                type="button"
                                onClick={() => handleOpenSessionLaunchModal(panel, bot.id)}
                                title={t(deskOsMsgs.newSessionTitle)}
                                data-testid={`desk-os-panel-new-session-${panel.id}`}
                                className="rounded border border-sky-400/30 bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-200 hover:bg-sky-500/30"
                              >
                                {t(deskOsMsgs.newSessionBtn)}
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </div>

                    {isSubtasksOpen && (
                      <div
                        data-testid={`desk-os-panel-subtasks-${panel.id}`}
                        className="shrink-0 space-y-1.5 border-b border-white/[0.07] bg-white/[0.02] px-2.5 py-2"
                      >
                        {panelProgress && (
                          <div className="flex items-center justify-between gap-2 pb-0.5">
                            <span className="truncate text-[10px] font-medium text-slate-400">
                              {panel.jiraKey ? `${panel.jiraKey} · ${panel.title}` : panel.title}
                            </span>
                            <TaskProgressBar
                              completed={panelProgress.completed}
                              total={panelProgress.total}
                              percent={panelProgress.percent}
                              hasFailure={panelProgress.hasFailure}
                              testId={`desk-os-panel-subtasks-progress-${panel.id}`}
                            />
                          </div>
                        )}
                        <form
                          onSubmit={(e) => {
                            e.preventDefault();
                            const draft = (subtaskDrafts[panel.id] ?? "").trim();
                            if (!draft) return;
                            setPanels((prev) => addTaskPanelSubtask(prev, panel.id, draft));
                            setSubtaskDrafts((prev) => ({ ...prev, [panel.id]: "" }));
                          }}
                          className="flex items-center gap-1.5"
                        >
                          <input
                            value={subtaskDrafts[panel.id] ?? ""}
                            onChange={(e) =>
                              setSubtaskDrafts((prev) => ({ ...prev, [panel.id]: e.target.value }))
                            }
                            placeholder={t(deskOsMsgs.subtaskInputPh)}
                            data-testid={`desk-os-panel-subtask-input-${panel.id}`}
                            className="min-w-0 flex-1 rounded border border-white/10 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/50"
                          />
                          <button
                            type="submit"
                            disabled={!(subtaskDrafts[panel.id] ?? "").trim()}
                            data-testid={`desk-os-panel-subtask-add-${panel.id}`}
                            className="shrink-0 rounded border border-sky-400/45 bg-sky-500/20 px-2 py-1 text-[10.5px] font-medium text-white hover:bg-sky-500/30 disabled:opacity-40"
                          >
                            {t(deskOsMsgs.subtaskAddBtn)}
                          </button>
                        </form>
                        {totalChecklistEntries === 0 ? (
                          <div className="text-[10px] text-slate-500">
                            {t(deskOsMsgs.subtaskEmptyHint)}
                          </div>
                        ) : (
                          <div className="max-h-36 space-y-1 overflow-y-auto">
                            {panelSubtasks.map((sub) => (
                              <div
                                key={sub.id}
                                className="flex items-center justify-between gap-2 rounded bg-white/[0.03] px-2 py-1 text-[11px]"
                              >
                                <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5">
                                  <input
                                    type="checkbox"
                                    checked={sub.done}
                                    onChange={() =>
                                      setPanels((prev) => toggleTaskPanelSubtask(prev, panel.id, sub.id))
                                    }
                                    data-testid={`desk-os-panel-subtask-check-${panel.id}-${sub.id}`}
                                    className="h-3.5 w-3.5 shrink-0 cursor-pointer accent-emerald-400"
                                  />
                                  <span
                                    className={`truncate ${
                                      sub.done ? "text-slate-500 line-through" : "text-slate-200"
                                    }`}
                                  >
                                    {sub.text}
                                  </span>
                                </label>
                                <button
                                  type="button"
                                  aria-label={t(deskOsMsgs.subtaskDeleteAria)}
                                  onClick={() =>
                                    setPanels((prev) => removeTaskPanelSubtask(prev, panel.id, sub.id))
                                  }
                                  data-testid={`desk-os-panel-subtask-del-${panel.id}-${sub.id}`}
                                  className="shrink-0 rounded px-1 text-[11px] text-slate-500 hover:bg-rose-500/20 hover:text-rose-200"
                                >
                                  {"×"}
                                </button>
                              </div>
                            ))}
                            {linkedTaskChecklists.map(({ task: linkedTk, items }) => (
                              <div
                                key={linkedTk.taskId}
                                className="space-y-1 rounded border border-white/[0.07] bg-white/[0.02] p-1.5"
                                data-testid={`desk-os-panel-task-subtasks-${panel.id}-${linkedTk.taskId}`}
                              >
                                <div className="truncate font-mono text-[9.5px] text-slate-400">
                                  {linkedTk.title}
                                </div>
                                {items.map((item) => (
                                  <div
                                    key={item.index}
                                    className="flex items-center justify-between gap-2 rounded bg-white/[0.025] px-1.5 py-0.5 text-[11px]"
                                  >
                                    <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5">
                                      <input
                                        type="checkbox"
                                        checked={item.checked}
                                        onChange={() =>
                                          handleToggleLinkedTaskChecklist(bot?.id, linkedTk, item.index)
                                        }
                                        data-testid={`desk-os-panel-task-check-${panel.id}-${linkedTk.taskId}-${item.index}`}
                                        className="h-3.5 w-3.5 shrink-0 cursor-pointer accent-sky-400"
                                      />
                                      <span
                                        className={`truncate ${
                                          item.checked ? "text-slate-500 line-through" : "text-slate-200"
                                        }`}
                                      >
                                        {item.text}
                                      </span>
                                    </label>
                                    <button
                                      type="button"
                                      aria-label={t(deskOsMsgs.subtaskDeleteAria)}
                                      onClick={() =>
                                        handleRemoveLinkedTaskChecklist(bot?.id, linkedTk, item.index)
                                      }
                                      data-testid={`desk-os-panel-task-del-${panel.id}-${linkedTk.taskId}-${item.index}`}
                                      className="shrink-0 rounded px-1 text-[11px] text-slate-500 hover:bg-rose-500/20 hover:text-rose-200"
                                    >
                                      {"×"}
                                    </button>
                                  </div>
                                ))}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Panel Body: Split View side-by-side when toggled on wide panels, else strictly selected tab */}
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden p-2">
                      {isSplit ? (
                        <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 overflow-hidden lg:grid-cols-2">
                          <div className="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-white/[0.08] bg-white/[0.015] p-1.5">
                            {teamPane}
                          </div>
                          <div className="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-white/[0.08] bg-white/[0.015] p-1.5">
                            {aiPane}
                          </div>
                        </div>
                      ) : activeTab === "ai" ? (
                        aiPane
                      ) : (
                        teamPane
                      )}
                    </div>
                  </section>
                );
              })}
              </div>
            </>
          )}
        </main>
      )}

      {/* Facebook Messenger-Style Minimized Chat Bubbles Dock (Bottom-Right) */}
      {minimized.length > 0 && (
        <div
          className="fixed bottom-4 right-4 z-40 flex flex-row-reverse items-end gap-2"
          aria-label={t(deskOsMsgs.messengerAria)}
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
                  title={t(deskOsMsgs.restoreBubble, { label })}
                  aria-label={t(deskOsMsgs.restoreBubble, { label })}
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
                  title={t(deskOsMsgs.closeBubble)}
                  aria-label={`${t(deskOsMsgs.closeBubble)}: ${label}`}
                  className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-slate-900/95 text-[10px] text-slate-300 opacity-0 ring-1 ring-white/20 transition-opacity hover:bg-rose-600 hover:text-white group-hover:opacity-100"
                  data-testid={`desk-os-bubble-close-${panel.id}`}
                >
                  {"×"}
                </button>

                <div className="pointer-events-none absolute bottom-full right-0 mb-2 hidden max-w-[190px] truncate rounded-lg border border-white/15 bg-[#0b1220]/95 px-2.5 py-1 text-[11px] text-slate-100 shadow-xl group-hover:block whitespace-nowrap">
                  {label}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {/* Dedicated AI Session Launch Modal */}
      {sessionModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
          onClick={() => !sessionModal.busy && setSessionModal(null)}
          data-testid="desk-os-session-launch-modal"
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => void handleSubmitSessionLaunch(e)}
            className="w-full max-w-md space-y-3 rounded-xl border border-white/14 bg-[#0b1222] p-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  {t(deskOsMsgs.sessionModalTitle)}
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-400">
                  {t(deskOsMsgs.sessionModalSub)}
                </p>
              </div>
              <button
                type="button"
                disabled={sessionModal.busy}
                onClick={() => setSessionModal(null)}
                aria-label={t(deskOsMsgs.sessionCancel)}
                className="rounded px-1.5 py-0.5 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
              >
                {"×"}
              </button>
            </div>

            {sessionModal.error && (
              <div className="rounded-lg border border-rose-400/35 bg-rose-500/12 px-2.5 py-1.5 text-[11px] text-rose-200">
                {sessionModal.error}
              </div>
            )}

            <div className="space-y-2.5 text-xs">
              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-300">
                  {t(deskOsMsgs.sessionBotLabel)}
                </span>
                <select
                  value={sessionModal.botId}
                  onChange={(e) => {
                    const nextBotId = e.target.value;
                    const nextBot = botMap.get(nextBotId);
                    setSessionModal((prev) =>
                      prev ? { ...prev, botId: nextBotId, repoPath: prev.repoPath || nextBot?.repo || "" } : null,
                    );
                  }}
                  data-testid="desk-os-session-bot-select"
                  className="w-full rounded-lg border border-white/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                >
                  {bots.map((b) => (
                    <option key={b.id} value={b.id}>
                      {`${b.name} (${b.kind})`}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-300">
                  {t(deskOsMsgs.sessionRepoLabel)}
                </span>
                <select
                  value={sessionModal.repoPath}
                  onChange={(e) =>
                    setSessionModal((prev) => (prev ? { ...prev, repoPath: e.target.value } : null))
                  }
                  data-testid="desk-os-session-repo-select"
                  className="w-full rounded-lg border border-white/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                >
                  <option value="">{t(deskOsMsgs.sessionRepoNone)}</option>
                  {sessionModal.repoPath &&
                    !orcaRepos.some((r) => r.path === sessionModal.repoPath) && (
                      <option value={sessionModal.repoPath}>{sessionModal.repoPath}</option>
                    )}
                  {orcaRepos.map((repo) => (
                    <option key={repo.orcaRepoId || repo.path} value={repo.path}>
                      {repo.name || repo.path}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block space-y-1">
                <span className="text-[11px] font-medium text-slate-300">
                  {t(deskOsMsgs.sessionPromptLabel)}
                </span>
                <textarea
                  rows={4}
                  value={sessionModal.prompt}
                  onChange={(e) =>
                    setSessionModal((prev) => (prev ? { ...prev, prompt: e.target.value } : null))
                  }
                  placeholder={t(deskOsMsgs.sessionPromptPh)}
                  data-testid="desk-os-session-prompt-input"
                  className="w-full resize-none rounded-lg border border-white/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                />
              </label>
            </div>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={sessionModal.busy}
                onClick={() => setSessionModal(null)}
                data-testid="desk-os-session-launch-cancel"
                className="rounded-lg border border-white/12 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/10 disabled:opacity-50"
              >
                {t(deskOsMsgs.sessionCancel)}
              </button>
              <button
                type="submit"
                disabled={sessionModal.busy || !sessionModal.botId}
                data-testid="desk-os-session-launch-submit"
                className="rounded-lg border border-sky-400/50 bg-sky-500/25 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-sky-500/35 disabled:opacity-50"
              >
                {sessionModal.busy ? t(deskOsMsgs.sessionLaunching) : t(deskOsMsgs.sessionLaunch)}
              </button>
            </div>
          </form>
        </div>
      )}

      {gateApprovalModal && (
        <GateApproveModal
          gate={gateApprovalModal.gate}
          resolution={gateApprovalModal.resolution}
          initialNote={gateApprovalModal.note}
          baDecisionSummary={gateApprovalModal.baDecisionSummary}
          repoPath={gateApprovalModal.repoPath}
          onOpenTicket={onOpenTicket}
          onCancel={() => setGateApprovalModal(null)}
          onConfirm={(gate, resolution, note) =>
            handleConfirmGateSuggestion(gateApprovalModal.panelId, gate, resolution, note)
          }
        />
      )}
    </div>
  );
}
