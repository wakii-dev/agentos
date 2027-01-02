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
import { VRTaskPanelDiffBody } from "./VRTaskPanelDiffBody";
import { deskOsMsgs } from "./deskMessages";
import type { BaDevDeskSummary, BaDevMessage, BaDevThread } from "./vrBaDevSync";
import {
  formatCountdown,
  type CommandSnippet,
  type DeskTodoItem,
  type StandupNotes,
} from "./vrDeskTools";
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
  loadTaskChatPresets,
  MAX_TASK_CHAT_PRESETS,
  MAX_VISIBLE_TASK_CHATS,
  minimizeTaskChatPanel,
  openTaskChatPanel,
  overwriteTaskChatPreset,
  partitionTaskChatPanels,
  pickSessionForTaskPanel,
  removeTaskPanelSubtask,
  renameTaskChatPreset,
  reorderTaskChatPanels,
  resolvePanelGateSuggestion,
  restoreTaskChatPanel,
  saveHomeDesktopConfig,
  saveTaskChatPanels,
  saveTaskChatPresets,
  setDefaultTaskChatPreset,
  setTaskPanelTab,
  toggleTaskPanelSubtask,
  updateTaskPanelContext,
  VALID_TASK_WORK_TYPES,
  type HomeDesktopConfig,
  type TaskChatPanelItem,
  type TaskChatPreset,
  type TaskChatSource,
  type TaskChatTabId,
  type TaskPanelMainTab,
  type TaskWorkType,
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
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
  // Shared Home tools state
  todos: DeskTodoItem[];
  onAddTodo: (text: string) => void;
  onToggleTodo: (id: string) => void;
  onDeleteTodo: (id: string) => void;
  onClearDoneTodos: () => void;
  notes: string;
  onChangeNotes: (text: string) => void;
  commandSnippets?: CommandSnippet[];
  onChangeCommandSnippets?: (next: CommandSnippet[]) => void;
  standupNotes?: StandupNotes;
  onChangeStandupNotes?: (next: StandupNotes) => void;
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
  taskChatPresets?: TaskChatPreset[];
  onChangeTaskChatPresets?: (updater: (prev: TaskChatPreset[]) => TaskChatPreset[]) => void;
  homeConfig?: HomeDesktopConfig;
  onChangeHomeConfig?: (updater: (prev: HomeDesktopConfig) => HomeDesktopConfig) => void;
  openWidgetPickerSignal?: number;
  externalOpenRequest?: {
    panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">;
    prefill?: string;
    autoOpenWorkbench?: boolean;
    version: number;
  } | null;
  // Quick modal triggers
  onOpenWidgetGallery?: () => void;
  onOpenBulkLauncher: () => void;
  onOpenBriefing: () => void;
  onOpenPalette: () => void;
  onOpenDeskSettings?: () => void;
  onNotify?: (msg: string) => void;
  // Cloud sync status & actions
  cloudSyncStatus?: "idle" | "syncing" | "synced" | "error" | "offline";
  cloudSyncError?: string | null;
  lastCloudSyncAt?: string | null;
  onTriggerCloudSync?: () => void;
  onRestorePresetsFromCloud?: () => void;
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
  onTaskAction,
  onOpenTicket,
  todos,
  onAddTodo,
  onToggleTodo,
  onDeleteTodo,
  onClearDoneTodos,
  notes,
  onChangeNotes,
  commandSnippets,
  onChangeCommandSnippets,
  standupNotes,
  onChangeStandupNotes,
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
  taskChatPresets: controlledPresets,
  onChangeTaskChatPresets: onControlledPresetsChange,
  homeConfig: controlledHomeConfig,
  onChangeHomeConfig: onControlledHomeConfigChange,
  openWidgetPickerSignal = 0,
  externalOpenRequest = null,
  onOpenWidgetGallery,
  onOpenBulkLauncher,
  onOpenBriefing,
  onOpenDeskSettings,
  onNotify,
  cloudSyncStatus = "idle",
  cloudSyncError = null,
  lastCloudSyncAt = null,
  onTriggerCloudSync,
  onRestorePresetsFromCloud,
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
  const [workbenchTriggers, setWorkbenchTriggers] = useState<Record<string, number>>({});
  const [teamPrefills, setTeamPrefills] = useState<Record<string, ExternalTeamPrefill>>({});
  const [refreshTicks, setRefreshTicks] = useState<Record<string, number>>({});
  const [sessionTasksByBot, setSessionTasksByBot] = useState<Record<string, BotTask[]>>({});
  const [taskSpecOverrides, setTaskSpecOverrides] = useState<Record<string, string>>(() => loadTaskSpecOverrides());
  const [subtaskDrafts, setSubtaskDrafts] = useState<Record<string, string>>({});
  const [localPresets, setLocalPresets] = useState<TaskChatPreset[]>(() => loadTaskChatPresets(userKey));
  const presets = controlledPresets ?? localPresets;
  const setPresets = useCallback(
    (updater: (prev: TaskChatPreset[]) => TaskChatPreset[]) => {
      if (onControlledPresetsChange) {
        onControlledPresetsChange(updater);
      } else {
        setLocalPresets(updater);
      }
    },
    [onControlledPresetsChange],
  );
  const [presetsOpen, setPresetsOpen] = useState(false);
  const [presetNameDraft, setPresetNameDraft] = useState("");
  const [renamingPresetId, setRenamingPresetId] = useState<string | null>(null);
  const [renamePresetDraft, setRenamePresetDraft] = useState("");
  const [confirmOverwritePresetId, setConfirmOverwritePresetId] = useState<string | null>(null);
  const [newTaskTitleDraft, setNewTaskTitleDraft] = useState("");
  const [newTaskTypeDraft, setNewTaskTypeDraft] = useState<TaskWorkType | "">("");
  const [draggingPanelId, setDraggingPanelId] = useState<string | null>(null);
  const [dragOverPanelId, setDragOverPanelId] = useState<string | null>(null);
  const addMenuRef = useRef<HTMLDivElement>(null);
  const presetsMenuRef = useRef<HTMLDivElement>(null);
  const defaultPresetAppliedRef = useRef<string | null>(null);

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
    if (!controlledPresets) {
      saveTaskChatPresets(userKey, localPresets);
    }
  }, [controlledPresets, localPresets, userKey]);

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
    if (!presetsOpen) return undefined;
    const onDocClick = (e: MouseEvent) => {
      if (presetsMenuRef.current && !presetsMenuRef.current.contains(e.target as Node)) {
        setPresetsOpen(false);
        setRenamingPresetId(null);
        setConfirmOverwritePresetId(null);
      }
    };
    window.addEventListener("click", onDocClick);
    return () => window.removeEventListener("click", onDocClick);
  }, [presetsOpen]);

  // Auto-load default startup preset once when no panels are open (supports delayed cloud hydration)
  useEffect(() => {
    if (panels.length > 0) return;
    const defaultPreset = presets.find((p) => p.isDefault && p.panels.length > 0);
    if (!defaultPreset || defaultPresetAppliedRef.current === defaultPreset.id) return;
    defaultPresetAppliedRef.current = defaultPreset.id;
    const now = Date.now();
    setPanels(() =>
      defaultPreset.panels.map((p, idx) => ({
        ...p,
        minimized: false,
        lastActiveAt: now + idx,
      })),
    );
    setScreen("work");
    onNotify?.(t(deskOsMsgs.presetsAppliedToast, { name: defaultPreset.name }));
  }, [onNotify, panels.length, presets, setPanels]);

  const { visible, minimized, placement } = useMemo(
    () => partitionTaskChatPanels(panels),
    [panels],
  );

  const effectiveMobilePanelId = useMemo(() => {
    if (maximizedId && visible.some((p) => p.id === maximizedId)) return maximizedId;
    if (activeMobilePanelId && visible.some((p) => p.id === activeMobilePanelId)) return activeMobilePanelId;
    return visible[0]?.id ?? null;
  }, [activeMobilePanelId, maximizedId, visible]);

  const handleMinimize = useCallback(
    (id: string) => {
      setPanels((prev) => minimizeTaskChatPanel(prev, id));
      setMaximizedId((prev) => (prev === id ? null : prev));
    },
    [setPanels],
  );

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
        if (renamingPresetId) {
          setRenamingPresetId(null);
          return;
        }
        if (confirmOverwritePresetId) {
          setConfirmOverwritePresetId(null);
          return;
        }
        if (sessionModal) {
          setSessionModal(null);
        } else if (presetsOpen) {
          setPresetsOpen(false);
        } else if (addOpen) {
          setAddOpen(false);
        } else if (maximizedId) {
          setMaximizedId(null);
        }
        return;
      }
      if (!inField && e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
        const lowerKey = e.key.toLowerCase();
        if (e.code === "KeyP" || lowerKey === "p") {
          e.preventDefault();
          setPresetsOpen((v) => !v);
          return;
        }
        if (e.code === "KeyZ" || lowerKey === "z") {
          if (effectiveMobilePanelId) {
            e.preventDefault();
            setScreen("work");
            setMaximizedId((prev) =>
              prev === effectiveMobilePanelId ? null : effectiveMobilePanelId,
            );
          }
          return;
        }
        if (e.code === "KeyM" || lowerKey === "m") {
          if (effectiveMobilePanelId) {
            e.preventDefault();
            handleMinimize(effectiveMobilePanelId);
          }
          return;
        }
        const match = /^Digit([1-6])$/.exec(e.code) || /^([1-6])$/.exec(e.key);
        if (match) {
          const slotIndex = Number(match[1]) - 1;
          const targetPanel = visible[slotIndex];
          if (targetPanel) {
            e.preventDefault();
            setScreen("work");
            setActiveMobilePanelId(targetPanel.id);
            setMaximizedId((prev) => (prev === targetPanel.id ? null : targetPanel.id));
            setPanels((prev) =>
              prev.map((p) => (p.id === targetPanel.id ? { ...p, lastActiveAt: Date.now() } : p)),
            );
          }
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    addOpen,
    confirmOverwritePresetId,
    effectiveMobilePanelId,
    gateApprovalModal,
    handleMinimize,
    maximizedId,
    presetsOpen,
    renamingPresetId,
    sessionModal,
    setPanels,
    visible,
  ]);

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
    if (externalOpenRequest.autoOpenWorkbench) {
      const targetId = externalOpenRequest.panel.id;
      setWorkbenchTriggers((prev) => ({
        ...prev,
        [targetId]: (prev[targetId] ?? 0) + 1,
      }));
    }
  }, [externalOpenRequest, openPanelWithNotice]);

  const smartSuggestedBot = useMemo(() => {
    const q = newTaskTitleDraft.trim().toLowerCase();
    if (!q || bots.length === 0) return null;
    const scoreBot = (b: BotBubble): number => {
      const hay = `${b.name} ${b.repo} ${b.kind} ${b.activeTask?.title ?? ""}`.toLowerCase();
      let score = b.status === "working" ? 1 : b.status === "idle" ? 2 : 0;
      for (const token of q.split(/\s+/).filter((w) => w.length >= 2)) {
        if (hay.includes(token)) score += 4;
      }
      if (/(react|modal|ui|css|layout|header|view|button)/.test(q) && /(dev|ui|front|alpha|chat)/.test(hay)) {
        score += 3;
      }
      if (/(api|backend|db|sql|server|sync|webhook)/.test(q) && /(dev|back|api|infra|terminal)/.test(hay)) {
        score += 3;
      }
      return score;
    };
    const ranked = [...bots].sort((a, b) => scoreBot(b) - scoreBot(a));
    return ranked[0] ?? null;
  }, [bots, newTaskTitleDraft]);

  const getWorkTypeLabel = useCallback((wt: TaskWorkType): string => {
    if (wt === "bugfix") return t(deskOsMsgs.workTypeBugfix);
    if (wt === "feature") return t(deskOsMsgs.workTypeFeature);
    if (wt === "test") return t(deskOsMsgs.workTypeTest);
    if (wt === "review") return t(deskOsMsgs.workTypeReview);
    return t(deskOsMsgs.workTypeRefactor);
  }, []);

  const handleToggleFocus = useCallback(() => {
    if (maximizedId) {
      setMaximizedId(null);
      return;
    }
    if (!effectiveMobilePanelId) {
      onNotify?.(t(deskOsMsgs.focusNoPanelHint));
      return;
    }
    setScreen("work");
    setMaximizedId(effectiveMobilePanelId);
  }, [effectiveMobilePanelId, maximizedId, onNotify]);

  const handleCreateTaskChat = (e: FormEvent) => {
    e.preventDefault();
    const targetBot = botMap.get(selectedBotId) ?? smartSuggestedBot ?? bots[0];
    if (!targetBot) return;
    const baseId = `ai_${targetBot.id}`;
    const alreadyVisible = visible.some((p) => p.id === baseId);
    const trimmedTitle = newTaskTitleDraft.trim();
    openPanelWithNotice({
      id: alreadyVisible ? `${baseId}_${Date.now()}` : baseId,
      source: "ai",
      title: trimmedTitle || targetBot.name,
      botId: targetBot.id,
      activeTab: "ai",
      panelTab: "chat",
      ...(newTaskTypeDraft ? { taskType: newTaskTypeDraft } : {}),
    });
    setNewTaskTitleDraft("");
    setNewTaskTypeDraft("");
    setAddOpen(false);
  };

  const handleSavePreset = (e: FormEvent) => {
    e.preventDefault();
    const name = presetNameDraft.trim().slice(0, 60);
    if (!name || visible.length === 0) return;
    const newPreset: TaskChatPreset = {
      id: `pr_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      name,
      panels: visible.slice(0, MAX_VISIBLE_TASK_CHATS).map((p) => ({ ...p, minimized: false })),
      updatedAt: new Date().toISOString(),
    };
    setPresets((prev) => [newPreset, ...prev].slice(0, MAX_TASK_CHAT_PRESETS));
    setPresetNameDraft("");
    onNotify?.(t(deskOsMsgs.presetsSavedToast, { name }));
  };

  const handleApplyPreset = (preset: TaskChatPreset) => {
    const now = Date.now();
    setPanels(() =>
      preset.panels.map((p, idx) => ({
        ...p,
        minimized: false,
        lastActiveAt: now + idx,
      })),
    );
    setScreen("work");
    setPresetsOpen(false);
    onNotify?.(t(deskOsMsgs.presetsAppliedToast, { name: preset.name }));
  };

  const defaultPreset = useMemo(() => presets.find((p) => p.isDefault) ?? null, [presets]);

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
      <header className="relative z-30 flex h-10 shrink-0 items-center justify-between gap-4 border-b border-white/[0.08] bg-[#080d1a]/95 px-4 backdrop-blur-md">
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
            onClick={handleToggleFocus}
            title={t(maximizedId ? deskOsMsgs.focusExitBtn : deskOsMsgs.focusEnterBtn)}
            data-testid="desk-os-focus-btn"
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium whitespace-nowrap shrink-0 transition-colors ${
              maximizedId
                ? "border-sky-400/45 bg-sky-500/18 text-sky-100 hover:bg-sky-500/28"
                : "border-white/[0.08] bg-white/[0.04] text-slate-300 hover:bg-white/[0.09] hover:text-white"
            }`}
          >
            <span>{t(maximizedId ? deskOsMsgs.focusExitBtn : deskOsMsgs.focusEnterBtn)}</span>
          </button>

          {onOpenDeskSettings && (
            <button
              type="button"
              onClick={onOpenDeskSettings}
              title={t(deskOsMsgs.settingsBtn)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-slate-300 whitespace-nowrap shrink-0 transition-colors hover:bg-white/[0.07] hover:text-white"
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

          {onTriggerCloudSync && (
            <button
              type="button"
              onClick={onTriggerCloudSync}
              title={
                cloudSyncStatus === "error" && cloudSyncError
                  ? cloudSyncError
                  : cloudSyncStatus === "synced" && lastCloudSyncAt
                    ? `${t(deskOsMsgs.cloudLabel)} ${lastCloudSyncAt}`
                    : cloudSyncStatus === "offline"
                      ? t(deskOsMsgs.cloudOfflineHint)
                      : t(deskOsMsgs.cloudLabel)
              }
              data-testid="desk-cloud-sync-btn"
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-medium whitespace-nowrap shrink-0 transition-colors ${
                cloudSyncStatus === "error"
                  ? "border-rose-400/40 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25"
                  : cloudSyncStatus === "synced"
                    ? "border-emerald-400/35 bg-emerald-500/12 text-emerald-200 hover:bg-emerald-500/20"
                    : "border-white/10 bg-white/[0.04] text-slate-300 hover:bg-white/10 hover:text-white"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  cloudSyncStatus === "error"
                    ? "bg-rose-400"
                    : cloudSyncStatus === "synced"
                      ? "bg-emerald-400"
                      : cloudSyncStatus === "syncing"
                        ? "bg-sky-400"
                        : "bg-slate-400"
                }`}
                aria-hidden="true"
              />
              <span className="font-mono tabular-nums">
                {cloudSyncStatus === "error"
                  ? `${t(deskOsMsgs.cloudLabel)} · ${t(deskOsMsgs.cloudError)}`
                  : cloudSyncStatus === "syncing"
                    ? t(deskOsMsgs.cloudSyncing)
                    : cloudSyncStatus === "synced" && lastCloudSyncAt
                      ? `${t(deskOsMsgs.cloudLabel)} ${lastCloudSyncAt}`
                      : cloudSyncStatus === "offline"
                        ? t(deskOsMsgs.cloudOffline)
                        : t(deskOsMsgs.cloudLabel)}
              </span>
            </button>
          )}

          <div ref={presetsMenuRef} className="relative">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setPresetsOpen((v) => !v);
              }}
              title={t(deskOsMsgs.presetsTitle)}
              data-testid="desk-os-presets-btn"
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium whitespace-nowrap transition-colors ${
                presetsOpen
                  ? "border-sky-400/45 bg-sky-500/18 text-white"
                  : "border-white/[0.08] bg-white/[0.04] text-slate-300 hover:bg-white/[0.09] hover:text-white"
              }`}
            >
              <span>{t(deskOsMsgs.presetsBtn)}</span>
              {presets.length > 0 && (
                <span className="font-mono text-[10.5px] tabular-nums opacity-75">
                  {presets.length}
                </span>
              )}
            </button>

            {presetsOpen && (
              <div
                onClick={(e) => e.stopPropagation()}
                data-testid="desk-os-presets-menu"
                className="absolute right-0 top-full z-40 mt-2 w-96 space-y-2.5 rounded-xl border border-white/12 bg-[#0d1424] p-3 shadow-2xl"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-100">
                    {t(deskOsMsgs.presetsTitle)}
                  </span>
                  {onRestorePresetsFromCloud && (
                    <button
                      type="button"
                      onClick={() => {
                        onRestorePresetsFromCloud();
                      }}
                      className="rounded border border-sky-400/35 bg-sky-500/12 px-1.5 py-0.5 text-[10px] font-medium text-sky-200 whitespace-nowrap hover:bg-sky-500/25"
                    >
                      {t(deskOsMsgs.presetsRestoreCloudBtn)}
                    </button>
                  )}
                </div>

                {defaultPreset && (
                  <div
                    data-testid="desk-os-presets-startup-banner"
                    className="rounded-lg border border-amber-400/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-100"
                  >
                    {t(deskOsMsgs.presetsStartupBanner, { name: defaultPreset.name })}
                  </div>
                )}

                <div className="space-y-1">
                  <form onSubmit={handleSavePreset} className="flex items-center gap-1.5">
                    <input
                      value={presetNameDraft}
                      onChange={(e) => setPresetNameDraft(e.target.value)}
                      placeholder={t(deskOsMsgs.presetsSavePh)}
                      data-testid="desk-os-preset-name-input"
                      className="min-w-0 flex-1 rounded-lg border border-white/10 bg-[#0b1220] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                    />
                    <button
                      type="submit"
                      disabled={!presetNameDraft.trim() || visible.length === 0}
                      data-testid="desk-os-preset-save-btn"
                      className="shrink-0 rounded-lg bg-sky-500 px-2.5 py-1.5 text-xs font-semibold text-slate-950 whitespace-nowrap hover:bg-sky-400 disabled:opacity-40"
                    >
                      {t(deskOsMsgs.presetsSaveBtn)}
                    </button>
                  </form>
                  {(visible.length === 0 || !presetNameDraft.trim()) && (
                    <p className="text-[10.5px] text-slate-500">
                      {visible.length === 0
                        ? t(deskOsMsgs.presetSaveHintNoPanel)
                        : t(deskOsMsgs.presetSaveHintNoName)}
                    </p>
                  )}
                </div>

                {presets.length === 0 ? (
                  <p className="py-2 text-center text-[11px] text-slate-500">
                    {t(deskOsMsgs.presetsEmpty)}
                  </p>
                ) : (
                  <div className="max-h-60 space-y-1.5 overflow-y-auto">
                    {presets.map((preset) => {
                      const isRenaming = renamingPresetId === preset.id;
                      const isConfirmOverwrite = confirmOverwritePresetId === preset.id;
                      return (
                        <div
                          key={preset.id}
                          data-testid={`desk-os-preset-row-${preset.id}`}
                          className="space-y-1.5 rounded-lg border border-white/10 bg-white/[0.03] p-2"
                        >
                          {isRenaming ? (
                            <form
                              onSubmit={(e) => {
                                e.preventDefault();
                                const clean = renamePresetDraft.trim();
                                if (!clean) return;
                                setPresets((prev) => renameTaskChatPreset(prev, preset.id, clean));
                                setRenamingPresetId(null);
                                onNotify?.(t(deskOsMsgs.presetsRenamedToast, { name: clean }));
                              }}
                              className="flex items-center gap-1"
                            >
                              <input
                                autoFocus
                                value={renamePresetDraft}
                                onChange={(e) => setRenamePresetDraft(e.target.value)}
                                data-testid={`desk-os-preset-rename-input-${preset.id}`}
                                className="min-w-0 flex-1 rounded border border-sky-400/50 bg-[#0b1220] px-2 py-1 text-xs text-slate-100 outline-none"
                              />
                              <button
                                type="submit"
                                data-testid={`desk-os-preset-rename-save-${preset.id}`}
                                className="rounded bg-sky-500 px-2 py-1 text-[10.5px] font-semibold text-slate-950 whitespace-nowrap"
                              >
                                {t(deskOsMsgs.presetsRenameSave)}
                              </button>
                              <button
                                type="button"
                                onClick={() => setRenamingPresetId(null)}
                                className="rounded border border-white/12 px-1.5 py-1 text-[10.5px] text-slate-300 whitespace-nowrap"
                              >
                                {t(deskOsMsgs.presetsRenameCancel)}
                              </button>
                            </form>
                          ) : (
                            <div className="space-y-1.5">
                              <button
                                type="button"
                                onClick={() => handleApplyPreset(preset)}
                                data-testid={`desk-os-preset-apply-${preset.id}`}
                                className="flex w-full min-w-0 items-center justify-between gap-2 text-left text-xs font-medium text-slate-100 hover:text-sky-200"
                              >
                                <span className="truncate">{preset.name}</span>
                                <span className="flex shrink-0 items-center gap-1.5 font-mono text-[10px] tabular-nums text-slate-400">
                                  <span>{preset.panels.length}</span>
                                  {preset.isDefault && (
                                    <span
                                      data-testid={`desk-os-preset-default-badge-${preset.id}`}
                                      className="font-sans text-[10px] font-semibold text-amber-300"
                                    >
                                      {t(deskOsMsgs.presetsDefaultBadge)}
                                    </span>
                                  )}
                                </span>
                              </button>
                              <div className="flex flex-wrap items-center gap-1">
                                <button
                                  type="button"
                                  title={t(
                                    preset.isDefault
                                      ? deskOsMsgs.presetsClearDefaultTitle
                                      : deskOsMsgs.presetsDefaultTitle,
                                  )}
                                  data-testid={`desk-os-preset-default-${preset.id}`}
                                  onClick={() =>
                                    setPresets((prev) =>
                                      setDefaultTaskChatPreset(
                                        prev,
                                        preset.isDefault ? null : preset.id,
                                      ),
                                    )
                                  }
                                  className={`rounded border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap transition-colors ${
                                    preset.isDefault
                                      ? "border-amber-400/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                                      : "border-white/10 text-slate-300 hover:bg-white/10 hover:text-white"
                                  }`}
                                >
                                  {t(deskOsMsgs.presetActionDefault)}
                                </button>
                                <button
                                  type="button"
                                  title={t(deskOsMsgs.presetsRenameTitle)}
                                  data-testid={`desk-os-preset-rename-${preset.id}`}
                                  onClick={() => {
                                    setRenamingPresetId(preset.id);
                                    setRenamePresetDraft(preset.name);
                                    setConfirmOverwritePresetId(null);
                                  }}
                                  className="rounded border border-white/10 px-1.5 py-0.5 text-[10px] font-medium text-slate-300 whitespace-nowrap hover:bg-white/10 hover:text-white"
                                >
                                  {t(deskOsMsgs.presetActionRename)}
                                </button>
                                <button
                                  type="button"
                                  title={t(deskOsMsgs.presetsOverwriteTitle)}
                                  data-testid={`desk-os-preset-update-${preset.id}`}
                                  onClick={() => {
                                    setConfirmOverwritePresetId((prev) =>
                                      prev === preset.id ? null : preset.id,
                                    );
                                    setRenamingPresetId(null);
                                  }}
                                  className="rounded border border-white/10 px-1.5 py-0.5 text-[10px] font-medium text-slate-300 whitespace-nowrap hover:bg-white/10 hover:text-sky-200"
                                >
                                  {t(deskOsMsgs.presetActionOverwrite)}
                                </button>
                                <button
                                  type="button"
                                  title={t(deskOsMsgs.presetsDeleteTitle)}
                                  data-testid={`desk-os-preset-delete-${preset.id}`}
                                  onClick={() =>
                                    setPresets((prev) => prev.filter((p) => p.id !== preset.id))
                                  }
                                  className="rounded border border-white/10 px-1.5 py-0.5 text-[10px] font-medium text-slate-300 whitespace-nowrap hover:border-rose-400/35 hover:bg-rose-500/20 hover:text-rose-200"
                                >
                                  {t(deskOsMsgs.presetActionDelete)}
                                </button>
                              </div>
                            </div>
                          )}

                          {isConfirmOverwrite && (
                            <div
                              data-testid={`desk-os-preset-overwrite-panel-${preset.id}`}
                              className="flex items-center justify-between gap-2 rounded border border-sky-400/35 bg-sky-500/12 px-2 py-1.5 text-[10.5px] text-sky-100"
                            >
                              <span>
                                {t(deskOsMsgs.presetsOverwriteMsg, {
                                  name: preset.name,
                                  n: visible.length,
                                })}
                              </span>
                              <button
                                type="button"
                                data-testid={`desk-os-preset-update-confirm-${preset.id}`}
                                onClick={() => {
                                  setPresets((prev) =>
                                    overwriteTaskChatPreset(prev, preset.id, visible),
                                  );
                                  setConfirmOverwritePresetId(null);
                                  onNotify?.(t(deskOsMsgs.presetsUpdatedToast, { name: preset.name }));
                                }}
                                className="shrink-0 rounded bg-sky-500 px-2 py-0.5 font-semibold text-slate-950"
                              >
                                {t(deskOsMsgs.presetsOverwriteConfirm)}
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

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
                  <input
                    value={newTaskTitleDraft}
                    onChange={(e) => setNewTaskTitleDraft(e.target.value)}
                    placeholder={t(deskOsMsgs.addTaskTitlePh)}
                    data-testid="desk-os-new-title"
                    className="w-full rounded-lg border border-white/10 bg-[#0b1220] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                  />

                  <div className="flex flex-wrap gap-1" role="group" aria-label={t(deskOsMsgs.panelContextType)}>
                    {VALID_TASK_WORK_TYPES.map((wt) => {
                      const active = newTaskTypeDraft === wt;
                      return (
                        <button
                          key={wt}
                          type="button"
                          onClick={() => setNewTaskTypeDraft((prev) => (prev === wt ? "" : wt))}
                          data-testid={`desk-os-new-type-${wt}`}
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap transition-colors ${
                            active
                              ? "border-sky-400/50 bg-sky-500/20 text-sky-100"
                              : "border-white/10 bg-white/[0.03] text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {getWorkTypeLabel(wt)}
                        </button>
                      );
                    })}
                  </div>

                  {smartSuggestedBot && (
                    <button
                      type="button"
                      onClick={() => setSelectedBotId(smartSuggestedBot.id)}
                      data-testid="desk-os-smart-bot-suggestion"
                      className="flex items-center justify-between rounded-lg border border-emerald-400/35 bg-emerald-500/12 px-2.5 py-1 text-[11px] text-emerald-100 hover:bg-emerald-500/20"
                    >
                      <span className="truncate">
                        {t(deskOsMsgs.smartBotSuggest, { name: smartSuggestedBot.name })}
                      </span>
                      <span className="shrink-0 font-mono text-[10px] opacity-80">
                        {smartSuggestedBot.kind}
                      </span>
                    </button>
                  )}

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

                  {bots.length === 0 && (
                    <div
                      className="space-y-1.5 rounded-lg border border-amber-400/25 bg-amber-500/10 p-2.5 text-[11px] text-amber-100"
                      data-testid="desk-os-no-ai-banner"
                    >
                      <div className="font-semibold">{t(deskOsMsgs.noAiBannerTitle)}</div>
                      <p className="leading-relaxed text-amber-100/80">{t(deskOsMsgs.noAiBannerDesc)}</p>
                      {onOpenDeskSettings && (
                        <button
                          type="button"
                          onClick={() => {
                            setAddOpen(false);
                            onOpenDeskSettings();
                          }}
                          className="rounded border border-amber-300/35 bg-amber-400/15 px-2 py-1 text-[10.5px] font-medium text-amber-50 hover:bg-amber-400/25"
                        >
                          {t(deskOsMsgs.noAiOpenSettings)}
                        </button>
                      )}
                    </div>
                  )}

                  <p className="text-[10.5px] leading-snug text-slate-500">
                    {t(deskOsMsgs.addTaskFreeHint)}
                  </p>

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
          onTaskAction={onTaskAction}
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
          commandSnippets={commandSnippets}
          onChangeCommandSnippets={onChangeCommandSnippets}
          standupNotes={standupNotes}
          onChangeStandupNotes={onChangeStandupNotes}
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
        <main className={`relative flex min-h-0 flex-1 flex-col overflow-hidden p-2.5 ${minimized.length > 0 ? "pb-16" : ""}`}>
          {visible.length === 0 ? (
            <div
              className="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 rounded-xl border border-dashed border-white/15 bg-[#090f1d]/70 p-6 text-center"
              data-testid="desk-os-empty"
            >
              <div className="max-w-md space-y-1.5">
                <h2 className="text-sm font-semibold text-slate-100">
                  {bots.length === 0 ? t(deskOsMsgs.noAiBannerTitle) : t(deskOsMsgs.emptyTitle)}
                </h2>
                <p className="text-xs leading-relaxed text-slate-400">
                  {bots.length === 0 ? t(deskOsMsgs.noAiBannerDesc) : t(deskOsMsgs.emptyDesc)}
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
                {bots.length === 0 && onOpenDeskSettings && (
                  <button
                    type="button"
                    onClick={onOpenDeskSettings}
                    className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3.5 py-2 text-xs font-medium text-white hover:bg-sky-500/30"
                    data-testid="desk-os-empty-open-settings"
                  >
                    {t(deskOsMsgs.noAiOpenSettings)}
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
                  const mainTab: TaskPanelMainTab = panel.panelTab ?? "chat";
                  const rawPr = (panel.prUrl ?? "").trim();
                  const prInvalid = rawPr.length > 0 && !/^https:\/\//i.test(rawPr);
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
                        availableBots={bots}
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
                      onDragOver={(e) => {
                        e.preventDefault();
                        if (dragOverPanelId !== panel.id) setDragOverPanelId(panel.id);
                      }}
                      onDragLeave={() => {
                        if (dragOverPanelId === panel.id) setDragOverPanelId(null);
                      }}
                      onDrop={(e) => {
                        e.preventDefault();
                        const sourceId = draggingPanelId || e.dataTransfer?.getData("text/plain") || "";
                        setDraggingPanelId(null);
                        setDragOverPanelId(null);
                        if (sourceId && sourceId !== panel.id) {
                          setPanels((prev) => reorderTaskChatPanels(prev, sourceId, panel.id));
                        }
                      }}
                      className={`${isMobileActive ? "flex" : "hidden md:flex"} min-h-0 min-w-0 flex-col overflow-hidden rounded-xl border bg-[#0b1120]/92 ${
                        dragOverPanelId === panel.id && draggingPanelId !== panel.id
                          ? "border-sky-400/70 ring-1 ring-sky-400/40"
                          : "border-white/[0.1]"
                      } ${spanClass}`}
                      data-testid={`desk-os-panel-${panel.id}`}
                      data-col-span={span}
                      data-active-tab={activeTab}
                      data-split-view={isSplit ? "true" : "false"}
                      data-mobile-active={isMobileActive ? "true" : "false"}
                    >
                    {/* Compact Task Chat Header — drag handle restricted to left title area */}
                    <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-white/[0.08] bg-white/[0.02] px-2.5">
                      <div
                        draggable
                        data-testid={`desk-os-panel-header-${panel.id}`}
                        onDragStart={(e) => {
                          setDraggingPanelId(panel.id);
                          if (e.dataTransfer) {
                            e.dataTransfer.effectAllowed = "move";
                            e.dataTransfer.setData("text/plain", panel.id);
                          }
                        }}
                        onDragEnd={() => {
                          setDraggingPanelId(null);
                          setDragOverPanelId(null);
                        }}
                        className="flex min-w-0 flex-1 cursor-grab items-center gap-1.5 active:cursor-grabbing"
                      >
                        <span className={`shrink-0 font-mono text-[9.5px] font-semibold ${meta.chip}`}>
                          {meta.label}
                        </span>
                        {panel.taskType && (
                          <span className="hidden shrink-0 font-mono text-[9.5px] text-slate-400 sm:inline">
                            {`· ${getWorkTypeLabel(panel.taskType)}`}
                          </span>
                        )}
                        {panel.jiraKey && (
                          <span className="shrink-0 font-mono text-[10.5px] font-medium text-amber-200/90">
                            {panel.jiraKey}
                          </span>
                        )}
                        <span className="truncate text-xs font-medium text-slate-100">
                          {panel.title}
                        </span>
                        {turnStatus && (
                          <>
                            <span className="hidden text-slate-600 sm:inline" aria-hidden="true">{"·"}</span>
                            <span
                              data-testid={`desk-os-panel-status-${panel.id}`}
                              className={`hidden shrink-0 font-mono text-[10px] font-medium sm:inline ${
                                gateSuggestion
                                  ? "text-amber-300"
                                  : (panel.linkedGateId && linkedGate) || (panel.openBlockers ?? 0) > 0
                                    ? "text-rose-300"
                                    : botGates.length > 0
                                      ? "text-amber-200"
                                      : "text-sky-300"
                              }`}
                            >
                              {turnStatus.label}
                            </span>
                          </>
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

                    {/* Wave 1: 3-Tab Main Switcher (Chat | Context & Note | Diff & Log) */}
                    <div
                      className="flex shrink-0 items-center justify-between gap-2 border-b border-white/[0.07] bg-white/[0.015] px-2.5 py-1"
                      role="tablist"
                      aria-label={panel.title}
                    >
                      <div className="inline-flex min-w-0 items-center gap-1 rounded-md bg-white/[0.04] p-0.5">
                        <button
                          type="button"
                          role="tab"
                          aria-selected={mainTab === "chat"}
                          onClick={(e) => {
                            e.stopPropagation();
                            setPanels((prev) =>
                              updateTaskPanelContext(prev, panel.id, { panelTab: "chat" }),
                            );
                          }}
                          data-testid={`desk-os-panel-main-chat-${panel.id}`}
                          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                            mainTab === "chat"
                              ? "bg-white/[0.14] text-white"
                              : "text-slate-400 hover:text-slate-100"
                          }`}
                        >
                          <span>{t(deskOsMsgs.panelTabChat)}</span>
                          {(botGates.length > 0 || (panel.openBlockers ?? 0) > 0) && (
                            <span className="font-mono text-[9.5px] font-semibold tabular-nums text-amber-300">
                              {botGates.length + (panel.openBlockers ?? 0)}
                            </span>
                          )}
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={mainTab === "context"}
                          onClick={(e) => {
                            e.stopPropagation();
                            setPanels((prev) =>
                              updateTaskPanelContext(prev, panel.id, {
                                panelTab: mainTab === "context" ? "chat" : "context",
                              }),
                            );
                          }}
                          data-testid={`desk-os-panel-subtasks-toggle-${panel.id}`}
                          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                            mainTab === "context"
                              ? "bg-white/[0.14] text-white"
                              : "text-slate-400 hover:text-slate-100"
                          }`}
                        >
                          <span>{t(deskOsMsgs.panelTabContext)}</span>
                          {panelProgress && (
                            <span className="font-mono text-[9.5px] tabular-nums text-emerald-300">
                              {`${panelProgress.completed}/${panelProgress.total}`}
                            </span>
                          )}
                        </button>
                        <button
                          type="button"
                          role="tab"
                          aria-selected={mainTab === "diff"}
                          onClick={(e) => {
                            e.stopPropagation();
                            setPanels((prev) =>
                              updateTaskPanelContext(prev, panel.id, { panelTab: "diff" }),
                            );
                          }}
                          data-testid={`desk-os-panel-main-diff-${panel.id}`}
                          className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] font-medium whitespace-nowrap transition-colors ${
                            mainTab === "diff"
                              ? "bg-white/[0.14] text-white"
                              : "text-slate-400 hover:text-slate-100"
                          }`}
                        >
                          <span>{t(deskOsMsgs.panelTabDiff)}</span>
                        </button>
                      </div>

                      {panel.branch && (
                        <span
                          className="hidden min-w-0 truncate font-mono text-[10px] text-slate-400 sm:inline"
                          title={panel.branch}
                        >
                          {panel.branch}
                        </span>
                      )}
                    </div>

                    {/* Panel Body */}
                    <div className="flex min-h-0 flex-1 flex-col overflow-hidden p-2">
                      {mainTab === "chat" ? (
                        <div className="flex min-h-0 flex-1 flex-col gap-1.5 overflow-hidden">
                          {/* Compact Chat channel switcher + AI controls */}
                          <div className="flex shrink-0 flex-wrap items-center justify-between gap-1.5 border-b border-white/[0.06] pb-1.5">
                            <div className="inline-flex items-center gap-1 rounded-md bg-white/[0.04] p-0.5">
                              <button
                                type="button"
                                role="tab"
                                aria-selected={!isSplit && activeTab === "team"}
                                aria-disabled={!hasTaskForBaChat}
                                title={!hasTaskForBaChat ? t(deskOsMsgs.panelTeamLockHint) : undefined}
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

                            {(isSplit || activeTab === "ai") && (
                              <div className="flex flex-wrap items-center gap-1">
                                {!isSplit && bot && (
                                  <button
                                    type="button"
                                    aria-disabled={!hasTaskForBaChat}
                                    title={hasTaskForBaChat ? (activeTaskForPanel?.title || taskTitleForPanel) : t(deskOsMsgs.openBaChatHint)}
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleOpenBaFromBot(panel.id);
                                    }}
                                    data-testid={`desk-os-panel-open-ba-${panel.id}`}
                                    className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap transition-colors ${
                                      hasTaskForBaChat
                                        ? "border-violet-400/45 bg-violet-500/18 text-violet-100 hover:bg-violet-500/32"
                                        : "cursor-not-allowed border-white/10 bg-white/[0.03] text-slate-500 hover:text-slate-300"
                                    }`}
                                  >
                                    {t(hasTaskForBaChat ? deskOsMsgs.openBaChatBtn : deskOsMsgs.openBaChatLockedBtn)}
                                  </button>
                                )}
                                {bots.length > 0 && (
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
                                )}
                                {bot && (
                                  <button
                                    type="button"
                                    onClick={() => handleOpenSessionLaunchModal(panel, bot.id)}
                                    title={t(deskOsMsgs.newSessionTitle)}
                                    data-testid={`desk-os-panel-new-session-${panel.id}`}
                                    className="rounded border border-sky-400/30 bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-200 whitespace-nowrap hover:bg-sky-500/30"
                                  >
                                    {t(deskOsMsgs.newSessionBtn)}
                                  </button>
                                )}
                              </div>
                            )}
                          </div>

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
                      ) : mainTab === "context" ? (
                        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-0.5 text-xs">
                          {/* Task Context Metadata */}
                          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                            <label className="space-y-1">
                              <span className="text-[10.5px] font-medium text-slate-400">
                                {t(deskOsMsgs.panelContextRepo)}
                              </span>
                              <input
                                value={panel.repo ?? ""}
                                onChange={(e) =>
                                  setPanels((prev) =>
                                    updateTaskPanelContext(prev, panel.id, { repo: e.target.value }),
                                  )
                                }
                                placeholder={t(deskOsMsgs.panelContextRepoPh)}
                                data-testid={`desk-os-panel-ctx-repo-${panel.id}`}
                                className="w-full rounded border border-white/10 bg-[#0d1527] px-2 py-1 font-mono text-[11px] text-slate-100 placeholder:text-slate-600 outline-none focus:border-sky-400/50"
                              />
                            </label>
                            <label className="space-y-1">
                              <span className="text-[10.5px] font-medium text-slate-400">
                                {t(deskOsMsgs.panelContextBranch)}
                              </span>
                              <input
                                value={panel.branch ?? ""}
                                onChange={(e) =>
                                  setPanels((prev) =>
                                    updateTaskPanelContext(prev, panel.id, { branch: e.target.value }),
                                  )
                                }
                                placeholder={t(deskOsMsgs.panelContextBranchPh)}
                                data-testid={`desk-os-panel-ctx-branch-${panel.id}`}
                                className="w-full rounded border border-white/10 bg-[#0d1527] px-2 py-1 font-mono text-[11px] text-slate-100 placeholder:text-slate-600 outline-none focus:border-sky-400/50"
                              />
                            </label>
                            <label className="space-y-1 sm:col-span-2">
                              <div className="flex items-center justify-between gap-2">
                                <span className="text-[10.5px] font-medium text-slate-400">
                                  {t(deskOsMsgs.panelContextPr)}
                                </span>
                                {rawPr && !prInvalid && (
                                  <a
                                    href={rawPr}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="text-[10.5px] font-medium text-sky-300 hover:underline"
                                  >
                                    {t(deskOsMsgs.panelContextOpenPr)}
                                  </a>
                                )}
                              </div>
                              <input
                                value={panel.prUrl ?? ""}
                                onChange={(e) =>
                                  setPanels((prev) =>
                                    updateTaskPanelContext(prev, panel.id, { prUrl: e.target.value }),
                                  )
                                }
                                placeholder={t(deskOsMsgs.panelContextPrPh)}
                                data-testid={`desk-os-panel-ctx-pr-${panel.id}`}
                                className={`w-full rounded border bg-[#0d1527] px-2 py-1 font-mono text-[11px] text-slate-100 placeholder:text-slate-600 outline-none ${
                                  prInvalid
                                    ? "border-rose-400/60 focus:border-rose-400"
                                    : "border-white/10 focus:border-sky-400/50"
                                }`}
                              />
                              {prInvalid && (
                                <p className="text-[10px] text-rose-300">
                                  {t(deskOsMsgs.panelContextPrErr)}
                                </p>
                              )}
                            </label>
                            <label className="space-y-1 sm:col-span-2">
                              <span className="text-[10.5px] font-medium text-slate-400">
                                {t(deskOsMsgs.panelContextType)}
                              </span>
                              <select
                                value={panel.taskType ?? ""}
                                onChange={(e) =>
                                  setPanels((prev) =>
                                    updateTaskPanelContext(prev, panel.id, {
                                      taskType: (e.target.value as TaskWorkType) || undefined,
                                    }),
                                  )
                                }
                                data-testid={`desk-os-panel-ctx-type-${panel.id}`}
                                className="w-full rounded border border-white/10 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 outline-none focus:border-sky-400/50"
                              >
                                <option value="">—</option>
                                {VALID_TASK_WORK_TYPES.map((wt) => (
                                  <option key={wt} value={wt}>
                                    {getWorkTypeLabel(wt)}
                                  </option>
                                ))}
                              </select>
                            </label>
                          </div>

                          {/* Unified Checklist */}
                          <div
                            data-testid={`desk-os-panel-subtasks-${panel.id}`}
                            className="space-y-1.5 border-t border-white/[0.07] pt-2.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-[10.5px] font-medium text-slate-300">
                                {t(deskOsMsgs.panelChecklistHeading)}
                              </span>
                              {panelProgress && (
                                <TaskProgressBar
                                  completed={panelProgress.completed}
                                  total={panelProgress.total}
                                  percent={panelProgress.percent}
                                  hasFailure={panelProgress.hasFailure}
                                  testId={`desk-os-panel-subtasks-progress-${panel.id}`}
                                />
                              )}
                            </div>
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
                                className="shrink-0 rounded border border-sky-400/45 bg-sky-500/20 px-2 py-1 text-[10.5px] font-medium text-white whitespace-nowrap hover:bg-sky-500/30 disabled:opacity-40"
                              >
                                {t(deskOsMsgs.subtaskAddBtn)}
                              </button>
                            </form>
                            {totalChecklistEntries === 0 ? (
                              <div className="text-[10.5px] text-slate-500">
                                {t(deskOsMsgs.subtaskEmptyHint)}
                              </div>
                            ) : (
                              <div className="max-h-40 space-y-1 overflow-y-auto">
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

                          {/* Per-task Scratchpad */}
                          <label className="flex flex-1 flex-col gap-1 border-t border-white/[0.07] pt-2.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-[10.5px] font-medium text-slate-300">
                                {t(deskOsMsgs.panelScratchpadLabel)}
                              </span>
                              <span className="font-mono text-[9.5px] tabular-nums text-slate-500">
                                {`${(panel.scratchpad ?? "").length}/2000`}
                              </span>
                            </div>
                            <textarea
                              value={panel.scratchpad ?? ""}
                              maxLength={2000}
                              onChange={(e) =>
                                setPanels((prev) =>
                                  updateTaskPanelContext(prev, panel.id, {
                                    scratchpad: e.target.value,
                                  }),
                                )
                              }
                              placeholder={t(deskOsMsgs.panelScratchpadPh)}
                              data-testid={`desk-os-panel-scratchpad-${panel.id}`}
                              className="min-h-[88px] flex-1 resize-y rounded border border-white/10 bg-[#0d1527] p-2 font-mono text-[11px] leading-relaxed text-slate-100 placeholder:text-slate-600 outline-none focus:border-sky-400/50"
                            />
                          </label>
                        </div>
                      ) : (
                        <VRTaskPanelDiffBody
                          userKey={userKey}
                          panel={panel}
                          linkedGate={linkedGate ?? botGates[0] ?? null}
                          linkedTasks={panelTasks}
                          autoOpenWorkbenchVersion={workbenchTriggers[panel.id] ?? 0}
                          onResolveGate={onResolveGate}
                          onTaskAction={onTaskAction}
                          onSendReviewToAi={(prompt, count) => {
                            const targetBot = (panel.botId ? botMap.get(panel.botId) : undefined) ?? bots[0];
                            setPanels((prev) => {
                              let next = updateTaskPanelContext(prev, panel.id, { panelTab: "chat" });
                              if (targetBot && panel.botId !== targetBot.id) {
                                next = linkTaskPanelBot(next, panel.id, targetBot.id);
                              }
                              return setTaskPanelTab(next, panel.id, "ai", Date.now());
                            });
                            setAiPrefills((prev) => ({
                              ...prev,
                              [panel.id]: {
                                text: prompt,
                                version: (prev[panel.id]?.version ?? 0) + 1,
                              },
                            }));
                            onNotify?.(t(deskOsMsgs.diffSentToAiToast, { n: count }));
                          }}
                          onNotify={onNotify}
                        />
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
