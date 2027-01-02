import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { t, useLocale } from "@/lib/i18n";
import type { GitCommitItem, TicketBoardRow, WatchFinding } from "@/lib/session";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { deskOsMsgs } from "./deskMessages";
import { DeskQuickNotesMarkdown } from "./DeskQuickNotesMarkdown";
import { VRCommandSnippetsWidgetBody } from "./VRCommandSnippetsWidgetBody";
import { VRGitCommitFeedWidgetBody } from "./VRGitCommitFeedWidgetBody";
import { VRJiraSyncWidgetBody } from "./VRJiraSyncWidgetBody";
import { VRStandupWidgetBody } from "./VRStandupWidgetBody";
import type { BaDevThread } from "./vrBaDevSync";
import {
  buildPriorityQueue,
  formatCountdown,
  getTodayDateKey,
  type CommandSnippet,
  type DeskTodoItem,
  type StandupNotes,
} from "./vrDeskTools";
import type { FocusSoundId } from "./vrFocusAudio";
import type { JiraSyncedIssue } from "./vrJiraSync";
import {
  DEFAULT_HOME_DESKTOP_CONFIG,
  getHomeWidgetSpanClass,
  HOME_WALLPAPERS,
  HOME_WIDGET_CATALOG,
  moveHomeWidget,
  pinHomeBuiltInWidget,
  pinHomeCustomWidget,
  removeHomeWidget,
  reorderHomeWidget,
  resizeHomeWidget,
  setHomeWallpaper,
  type HomeBuiltInWidgetId,
  type HomeDesktopConfig,
  type HomePinnedWidget,
  type HomeWidgetSize,
} from "./vrTaskChatGrid";
import {
  sanitizeSafeHttpUrl,
  type CustomAddonKind,
  type CustomWidgetDefinition,
} from "./vrWidgets";

const TIMER_PRESETS = [25, 50, 15, 5];
const WIDGET_SIZES: HomeWidgetSize[] = ["S", "M", "L"];

export interface VRDeskOSHomeScreenProps {
  displayUserName: string;
  clockText: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  findings?: WatchFinding[];
  tickets?: TicketBoardRow[];
  gateWarnMin?: number;
  gateSlaMin?: number;
  onResolveGate?: (gate: PendingGate, resolution: string) => Promise<void>;
  onOpenTicket?: (ticketId: string) => void;
  knownThreads: BaDevThread[];
  visibleChatCount: number;
  totalOpenBlockers: number;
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
  customWidgetDefs: CustomWidgetDefinition[];
  onCreateCustomWidgetDef: (def: CustomWidgetDefinition, mountNow: boolean) => void;
  onUpdateCustomWidgetDef: (id: string, updater: (prev: CustomWidgetDefinition) => CustomWidgetDefinition) => void;
  onDeleteCustomWidgetDef: (id: string) => void;
  homeConfig: HomeDesktopConfig;
  onChangeHomeConfig: (updater: (prev: HomeDesktopConfig) => HomeDesktopConfig) => void;
  onOpenJiraIssue: (prompt: string, issue: JiraSyncedIssue) => void;
  onOpenCommitJiraKey?: (jiraKey: string, commit: GitCommitItem) => void;
  onOpenAiChat: (bot: BotBubble) => void;
  onOpenThreadChat: (thread: BaDevThread) => void;
  onOpenWorkScreen: () => void;
  onOpenWidgetGallery?: () => void;
  openWidgetPickerSignal?: number;
  onOpenBulkLauncher: () => void;
  onOpenBriefing: () => void;
  onNotify?: (msg: string) => void;
  commandSnippets?: CommandSnippet[];
  onChangeCommandSnippets?: (next: CommandSnippet[]) => void;
  standupNotes?: StandupNotes;
  onChangeStandupNotes?: (next: StandupNotes) => void;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
}

interface DockAppItem {
  id: string;
  label: string;
  badge: number;
  active?: boolean;
  surfaceClass: string;
  icon: ReactNode;
  onClick: () => void;
}

function getBuiltInWidgetMeta(builtInId: HomeBuiltInWidgetId): { title: string; subtitle: string } {
  switch (builtInId) {
    case "jira":
      return { title: t(deskOsMsgs.wJiraTitle), subtitle: t(deskOsMsgs.wJiraSub) };
    case "priority_queue":
      return { title: t(deskOsMsgs.wPqTitle), subtitle: t(deskOsMsgs.wPqSub) };
    case "kpi":
      return { title: t(deskOsMsgs.wKpiTitle), subtitle: t(deskOsMsgs.wKpiSub) };
    case "pomodoro":
      return { title: t(deskOsMsgs.wPomoTitle), subtitle: t(deskOsMsgs.wPomoSub) };
    case "checklist":
      return { title: t(deskOsMsgs.wCheckTitle), subtitle: t(deskOsMsgs.wCheckSub) };
    case "notes":
      return { title: t(deskOsMsgs.wNotesTitle), subtitle: t(deskOsMsgs.wNotesSub) };
    case "sessions":
      return { title: t(deskOsMsgs.wSessTitle), subtitle: t(deskOsMsgs.wSessSub) };
    case "git_commits":
      return { title: t(deskOsMsgs.wGitTitle), subtitle: t(deskOsMsgs.wGitSub) };
    case "snippets":
      return { title: t(deskOsMsgs.wSnippetsTitle), subtitle: t(deskOsMsgs.wSnippetsSub) };
    case "standup":
      return { title: t(deskOsMsgs.wStandupTitle), subtitle: t(deskOsMsgs.wStandupSub) };
  }
}

export function VRDeskOSHomeScreen({
  displayUserName,
  clockText,
  bots,
  gates,
  companyTasks,
  findings = [],
  tickets = [],
  gateWarnMin = 15,
  gateSlaMin = 30,
  onResolveGate,
  onOpenTicket,
  knownThreads,
  visibleChatCount,
  totalOpenBlockers,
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
  homeConfig,
  onChangeHomeConfig,
  onOpenJiraIssue,
  onOpenCommitJiraKey,
  onOpenAiChat,
  onOpenThreadChat,
  onOpenWorkScreen,
  onOpenWidgetGallery,
  openWidgetPickerSignal = 0,
  onOpenBulkLauncher,
  onOpenBriefing,
  onNotify,
  commandSnippets = [],
  onChangeCommandSnippets,
  standupNotes,
  onChangeStandupNotes,
  onTaskAction,
}: VRDeskOSHomeScreenProps) {
  // Subscribe to runtime locale changes so vi <-> en switches re-render cleanly.
  useLocale();
  const effectiveStandupNotes = standupNotes ?? { dateKey: getTodayDateKey(), text: "" };

  const [editMode, setEditMode] = useState(false);
  const [triageCollapsed, setTriageCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem("agentos.deskos.triage_collapsed.v1") === "1";
    } catch {
      return false;
    }
  });
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerTab, setPickerTab] = useState<"catalog" | "custom">("catalog");
  const [draggedWidgetId, setDraggedWidgetId] = useState<string | null>(null);
  const [dragOverWidgetId, setDragOverWidgetId] = useState<string | null>(null);
  const [todoDraft, setTodoDraft] = useState("");
  const [resolvingGateIds, setResolvingGateIds] = useState<Record<string, boolean>>({});
  const handleInlineGateDecision = async (gate: PendingGate, resolution: string) => {
    if (!onResolveGate) return;
    setResolvingGateIds((prev) => ({ ...prev, [gate.gateId]: true }));
    try {
      await onResolveGate(gate, resolution);
    } finally {
      setResolvingGateIds((prev) => {
        const next = { ...prev };
        delete next[gate.gateId];
        return next;
      });
    }
  };
  const [nowMs, setNowMs] = useState(() => Date.now());

  // Quick Notes Markdown state
  const [notesTab, setNotesTab] = useState<"write" | "preview">("write");
  const [notesCopied, setNotesCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  // Custom widget create/edit state
  const [editingCustomId, setEditingCustomId] = useState<string | null>(null);
  const [customTitle, setCustomTitle] = useState("");
  const [customKind, setCustomKind] = useState<CustomAddonKind>("metric_card");
  const [customUnit, setCustomUnit] = useState("item");
  const [customValue, setCustomValue] = useState("0");
  const [customTarget, setCustomTarget] = useState("10");
  const [customLines, setCustomLines] = useState("");
  const [customEmbedUrl, setCustomEmbedUrl] = useState("");

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 30000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const resetCustomForm = () => {
    setEditingCustomId(null);
    setCustomTitle("");
    setCustomKind("metric_card");
    setCustomUnit("item");
    setCustomValue("0");
    setCustomTarget("10");
    setCustomLines("");
    setCustomEmbedUrl("");
  };

  useEffect(() => {
    if (openWidgetPickerSignal > 0) {
      resetCustomForm();
      setPickerTab("catalog");
      setPickerOpen(true);
    }
  }, [openWidgetPickerSignal]);

  useEffect(() => {
    if (!pickerOpen) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPickerOpen(false);
        resetCustomForm();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pickerOpen]);

  const openUnifiedWidgetPicker = (tab: "catalog" | "custom" = "catalog") => {
    if (tab === "custom") {
      resetCustomForm();
    }
    setPickerTab(tab);
    setPickerOpen(true);
    onOpenWidgetGallery?.();
  };

  const closeWidgetPicker = () => {
    setPickerOpen(false);
    resetCustomForm();
  };

  const openEditCustomWidget = (def: CustomWidgetDefinition) => {
    setEditingCustomId(def.id);
    setCustomTitle(def.title);
    setCustomKind(def.kind);
    if (def.kind === "metric_card") {
      setCustomValue(String(def.metricValue ?? 0));
      setCustomTarget(def.metricTarget ? String(def.metricTarget) : "");
      setCustomUnit(def.metricUnit ?? "");
      setCustomLines("");
      setCustomEmbedUrl("");
    } else if (def.kind === "checklist_custom") {
      setCustomLines((def.items ?? []).map((item) => item.text).join("\n"));
      setCustomEmbedUrl("");
    } else if (def.kind === "link_board") {
      setCustomLines((def.links ?? []).map((lk) => `${lk.label} | ${lk.url}`).join("\n"));
      setCustomEmbedUrl("");
    } else {
      setCustomEmbedUrl(def.embedUrl ?? "");
      setCustomLines("");
    }
    setPickerTab("custom");
    setPickerOpen(true);
  };

  const focusSoundOptions = useMemo<Array<{ id: FocusSoundId; label: string }>>(
    () => [
      { id: "off", label: t(deskOsMsgs.soundOff) },
      { id: "rain", label: t(deskOsMsgs.soundRain) },
      { id: "brown", label: t(deskOsMsgs.soundBrown) },
      { id: "breeze", label: t(deskOsMsgs.soundBreeze) },
    ],
    [],
  );

  const workingCount = useMemo(() => bots.filter((b) => b.status === "working").length, [bots]);
  const failedTasksList = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed"),
    [companyTasks],
  );
  const blockedBotsList = useMemo(() => bots.filter((b) => b.status === "blocked"), [bots]);
  const failedTasksCount = failedTasksList.length;
  const blockedBotsCount = blockedBotsList.length;
  const doneTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "done").length,
    [companyTasks],
  );
  const activeTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "active").length,
    [companyTasks],
  );
  const openTodosCount = useMemo(() => todos.filter((item) => !item.done).length, [todos]);
  const priorityQueue = useMemo(
    () =>
      buildPriorityQueue({
        gates,
        failedTasks: failedTasksList,
        blockedBots: blockedBotsList,
        findings,
        tickets,
        nowMs,
        warnMin: gateWarnMin,
        slaMin: gateSlaMin,
      }),
    [blockedBotsList, failedTasksList, findings, gateSlaMin, gateWarnMin, gates, nowMs, tickets],
  );
  const botById = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);

  const customDefMap = useMemo(
    () => new Map(customWidgetDefs.map((d) => [d.id, d])),
    [customWidgetDefs],
  );

  const wallpaperMeta = useMemo(
    () => HOME_WALLPAPERS.find((w) => w.id === homeConfig.wallpaper) ?? HOME_WALLPAPERS[0],
    [homeConfig.wallpaper],
  );

  const handleTodoSubmit = (e: FormEvent) => {
    e.preventDefault();
    const clean = todoDraft.trim();
    if (!clean) return;
    onAddTodo(clean);
    setTodoDraft("");
  };

  const handleCopyNotes = () => {
    if (!notes) return;
    void navigator.clipboard?.writeText(notes).catch(() => {});
    setNotesCopied(true);
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = window.setTimeout(() => setNotesCopied(false), 1800);
  };

  const handleExportNotesMd = () => {
    const dateStamp = new Date().toISOString().slice(0, 10);
    const blob = new Blob([notes], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `desk-notes-${dateStamp}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const handleCreateCustomSubmit = (e: FormEvent) => {
    e.preventDefault();
    const title = customTitle.trim() || t(deskOsMsgs.customDefaultTitle);
    const targetId =
      editingCustomId ?? `cw_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    const prevDef = editingCustomId ? customDefMap.get(editingCustomId) : undefined;
    const prevDoneByText = new Map(
      (prevDef?.items ?? []).map((item) => [item.text.trim(), item.done]),
    );

    let def: CustomWidgetDefinition;
    if (customKind === "metric_card") {
      const val = Number.parseFloat(customValue);
      const tgt = Number.parseFloat(customTarget);
      def = {
        id: targetId,
        kind: "metric_card",
        title,
        metricValue: Number.isFinite(val) ? val : 0,
        metricTarget: Number.isFinite(tgt) && tgt > 0 ? tgt : undefined,
        metricUnit: customUnit.trim() || undefined,
      };
    } else if (customKind === "checklist_custom") {
      const items = customLines
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 20)
        .map((text, idx) => ({
          id: `${targetId}_i_${idx}`,
          text,
          done: prevDoneByText.get(text) ?? false,
        }));
      def = {
        id: targetId,
        kind: "checklist_custom",
        title,
        items,
      };
    } else if (customKind === "link_board") {
      const links = customLines
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 12)
        .map((raw, idx) => {
          const [rawLabel, rawUrl] = raw.split("|").map((s) => s.trim());
          const candidateUrl = rawUrl ?? rawLabel;
          const safe = sanitizeSafeHttpUrl(candidateUrl) ?? "https://example.com";
          return {
            id: `${targetId}_l_${idx}`,
            label: rawUrl ? rawLabel || safe : safe,
            url: safe,
          };
        });
      def = {
        id: targetId,
        kind: "link_board",
        title,
        links,
      };
    } else {
      const safe = sanitizeSafeHttpUrl(customEmbedUrl) ?? "";
      def = {
        id: targetId,
        kind: "embed_frame",
        title,
        embedUrl: safe,
      };
    }

    if (editingCustomId) {
      onUpdateCustomWidgetDef(editingCustomId, () => def);
      closeWidgetPicker();
      onNotify?.(t(deskOsMsgs.customUpdatedToast, { title }));
      return;
    }

    onCreateCustomWidgetDef(def, false);
    onChangeHomeConfig((prev) =>
      pinHomeCustomWidget(prev, def.id, customKind === "embed_frame" ? "L" : "S"),
    );
    closeWidgetPicker();
    onNotify?.(t(deskOsMsgs.customCreatedToast, { title }));
  };

  const dockApps: DockAppItem[] = [
    {
      id: "app-chat",
      label: t(deskOsMsgs.dockChat),
      badge: totalOpenBlockers,
      active: visibleChatCount > 0,
      surfaceClass: "from-violet-500/80 to-indigo-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M7 8.5h10M7 12.5h6M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v8a2.5 2.5 0 0 1-2.5 2.5H9l-4.5 3v-3A2.5 2.5 0 0 1 4 14.5v-8Z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
      onClick: onOpenWorkScreen,
    },
    {
      id: "app-ai",
      label: t(deskOsMsgs.dockAi),
      badge: blockedBotsCount,
      active: workingCount > 0,
      surfaceClass: "from-sky-500/80 to-cyan-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect x="4" y="6" width="16" height="12" rx="3" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="9.5" cy="12" r="1.25" fill="currentColor" />
          <circle cx="14.5" cy="12" r="1.25" fill="currentColor" />
          <path d="M12 3v3" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      ),
      onClick: () => {
        if (bots[0]) {
          onOpenAiChat(bots[0]);
        } else {
          onOpenWorkScreen();
        }
      },
    },
    {
      id: "app-gates",
      label: t(deskOsMsgs.dockGatesLabel),
      badge: gates.length,
      surfaceClass: "from-amber-500/80 to-orange-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M12 3 4.5 6.5v5.5c0 4.6 3.2 8.7 7.5 9.8 4.3-1.1 7.5-5.2 7.5-9.8V6.5L12 3Z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
          <path
            d="m9.5 12.5 1.8 1.8 3.4-3.8"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
      onClick: onOpenBulkLauncher,
    },
    {
      id: "app-widgets",
      label: t(deskOsMsgs.dockWidgets),
      badge: customWidgetDefs.length,
      surfaceClass: "from-emerald-500/80 to-teal-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect x="4" y="4" width="7" height="7" rx="1.8" stroke="currentColor" strokeWidth="1.8" />
          <rect x="13" y="4" width="7" height="7" rx="1.8" stroke="currentColor" strokeWidth="1.8" />
          <rect x="4" y="13" width="7" height="7" rx="1.8" stroke="currentColor" strokeWidth="1.8" />
          <path d="M16.5 13.5v6M13.5 16.5h6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      ),
      onClick: () => openUnifiedWidgetPicker("catalog"),
    },
    {
      id: "app-todo",
      label: t(deskOsMsgs.dockTodo),
      badge: openTodosCount,
      surfaceClass: "from-blue-500/80 to-indigo-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M9 7h10M9 12h10M9 17h10M4.5 7l1 1 2-2M4.5 12l1 1 2-2M4.5 17l1 1 2-2"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
      onClick: () => {
        const pinnedChecklist = homeConfig.widgets.some(
          (w) => w.kind === "builtin" && w.builtInId === "checklist",
        );
        if (!pinnedChecklist) {
          onChangeHomeConfig((prev) => pinHomeBuiltInWidget(prev, "checklist"));
        }
        window.setTimeout(() => {
          const input = document.getElementById("desk-os-todo-input");
          if (input) {
            input.scrollIntoView({ behavior: "smooth", block: "center" });
            input.focus();
          }
        }, 40);
      },
    },
    {
      id: "app-briefing",
      label: t(deskOsMsgs.dockBriefing),
      badge: failedTasksCount,
      surfaceClass: "from-rose-500/80 to-pink-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M7 4.5h10A2.5 2.5 0 0 1 19.5 7v10a2.5 2.5 0 0 1-2.5 2.5H7A2.5 2.5 0 0 1 4.5 17V7A2.5 2.5 0 0 1 7 4.5Z"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <path d="M8.5 9.5h7M8.5 13h7M8.5 16.5h4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      ),
      onClick: onOpenBriefing,
    },
  ];

  const renderBuiltInBody = (builtInId: HomeBuiltInWidgetId) => {
    switch (builtInId) {
      case "jira":
        return (
          <div className="min-h-0 flex-1 overflow-y-auto">
            <VRJiraSyncWidgetBody onSendIssueToCenter={onOpenJiraIssue} />
          </div>
        );

      case "priority_queue":
        return (
          <div
            className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto"
            data-testid="desk-os-priority-queue-body"
          >
            {priorityQueue.length === 0 ? (
              <div className="flex flex-1 flex-col items-center justify-center gap-1 py-6 text-center">
                <span className="text-xs font-medium text-emerald-300">
                  {t(deskOsMsgs.pqEmptyTitle)}
                </span>
                <span className="text-[11px] text-slate-500">{t(deskOsMsgs.pqEmptyDesc)}</span>
              </div>
            ) : (
              priorityQueue.slice(0, 8).map((item) => {
                const sevClass =
                  item.severity === "urgent"
                    ? "bg-rose-500/20 text-rose-200 border-rose-400/40"
                    : item.severity === "high"
                      ? "bg-amber-500/20 text-amber-200 border-amber-400/40"
                      : "bg-slate-500/20 text-slate-200 border-white/15";
                const sevLabel =
                  item.severity === "urgent"
                    ? t(deskOsMsgs.sevUrgent)
                    : item.severity === "high"
                      ? t(deskOsMsgs.sevHigh)
                      : t(deskOsMsgs.sevNormal);
                const gate = item.gate;
                const isBusy = gate ? Boolean(resolvingGateIds[gate.gateId]) : false;
                const targetBot =
                  item.bot ?? (item.task?.botId ? botById.get(item.task.botId) : undefined) ?? bots[0];

                return (
                  <div
                    key={item.id}
                    className="flex flex-col gap-1.5 rounded-xl border border-white/[0.08] bg-white/[0.03] p-2.5"
                    data-testid={`desk-os-pq-item-${item.id}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span
                          className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-[9.5px] font-semibold ${sevClass}`}
                        >
                          {sevLabel}
                        </span>
                        {item.subtitle && (
                          <span className="truncate text-[11px] text-slate-400">{item.subtitle}</span>
                        )}
                      </div>
                      {item.slaRemainingMin !== null && (
                        <span
                          className={`shrink-0 font-mono text-[10px] tabular-nums ${
                            item.slaRemainingMin <= 0 ? "text-rose-300" : "text-amber-300"
                          }`}
                        >
                          {item.slaRemainingMin <= 0
                            ? t(deskOsMsgs.slaOver, { m: Math.abs(item.slaRemainingMin) })
                            : t(deskOsMsgs.slaLeft, { m: item.slaRemainingMin })}
                        </span>
                      )}
                    </div>

                    <div className="line-clamp-2 text-xs font-medium text-slate-100">{item.title}</div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                      {gate && onResolveGate && (
                        <>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => {
                              setResolvingGateIds((prev) => ({ ...prev, [gate.gateId]: true }));
                              void onResolveGate(gate, gate.options[0] || "approve").finally(() =>
                                setResolvingGateIds((prev) => {
                                  const copy = { ...prev };
                                  delete copy[gate.gateId];
                                  return copy;
                                }),
                              );
                            }}
                            className="rounded-lg border border-emerald-400/45 bg-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-100 hover:bg-emerald-500/32 disabled:opacity-45"
                            data-testid={`desk-os-pq-approve-${gate.gateId}`}
                          >
                            {isBusy ? t(deskOsMsgs.sending) : t(deskOsMsgs.approve)}
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => {
                              setResolvingGateIds((prev) => ({ ...prev, [gate.gateId]: true }));
                              void onResolveGate(gate, "reject").finally(() =>
                                setResolvingGateIds((prev) => {
                                  const copy = { ...prev };
                                  delete copy[gate.gateId];
                                  return copy;
                                }),
                              );
                            }}
                            className="rounded-lg border border-rose-400/35 bg-rose-500/12 px-2.5 py-1 text-[11px] font-medium text-rose-200 hover:bg-rose-500/25 disabled:opacity-45"
                            data-testid={`desk-os-pq-reject-${gate.gateId}`}
                          >
                            {t(deskOsMsgs.reject)}
                          </button>
                        </>
                      )}

                      {item.kind === "urgent_ticket" && item.ticket && onOpenTicket && (
                        <button
                          type="button"
                          onClick={() => onOpenTicket(item.ticket!.id)}
                          className="rounded-lg border border-white/14 bg-white/[0.05] px-2.5 py-1 text-[11px] text-sky-200 hover:bg-white/[0.1]"
                        >
                          {t(deskOsMsgs.openTicketArrow)}
                        </button>
                      )}

                      {(item.kind === "blocked_bot" || item.kind === "failed_task") && targetBot && (
                        <button
                          type="button"
                          onClick={() => onOpenAiChat(targetBot)}
                          className="rounded-lg border border-sky-400/35 bg-sky-500/15 px-2.5 py-1 text-[11px] text-sky-100 hover:bg-sky-500/28"
                        >
                          {t(deskOsMsgs.openAiArrow)}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        );

      case "kpi":
        return (
          <div className="flex flex-1 flex-col justify-between gap-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">{t(deskOsMsgs.kpiRunning)}</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-emerald-300">
                  {workingCount}
                </div>
              </div>
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">{t(deskOsMsgs.kpiGates)}</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-amber-300">
                  {gates.length}
                </div>
              </div>
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">{t(deskOsMsgs.kpiActive)}</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-sky-300">
                  {activeTasksCount}
                </div>
              </div>
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">{t(deskOsMsgs.kpiDone)}</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-slate-100">
                  {doneTasksCount}
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between border-t border-white/[0.08] pt-2 text-[11px] text-slate-400">
              <span className="tabular-nums">{t(deskOsMsgs.kpiFailed, { n: failedTasksCount })}</span>
              <button
                type="button"
                onClick={() => openUnifiedWidgetPicker("catalog")}
                className="whitespace-nowrap text-sky-300 hover:text-sky-200 hover:underline"
              >
                {t(deskOsMsgs.kpiGalleryLink)}
              </button>
            </div>
          </div>
        );

      case "checklist":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2.5">
            <form onSubmit={handleTodoSubmit} className="flex items-center gap-1.5">
              <input
                id="desk-os-todo-input"
                value={todoDraft}
                onChange={(e) => setTodoDraft(e.target.value)}
                placeholder={t(deskOsMsgs.todoPh)}
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[0.05] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
              />
              <button
                type="submit"
                disabled={!todoDraft.trim()}
                className="shrink-0 whitespace-nowrap rounded-lg bg-sky-500/25 px-2.5 py-1.5 text-xs font-medium text-sky-100 hover:bg-sky-500/35 disabled:opacity-45"
              >
                {t(deskOsMsgs.todoAdd)}
              </button>
            </form>
            <div className="min-h-0 flex-1 space-y-1 overflow-y-auto">
              {todos.length === 0 ? (
                <p className="py-4 text-center text-[11px] text-slate-500">
                  {t(deskOsMsgs.todoEmpty)}
                </p>
              ) : (
                todos.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-white/[0.05]"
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
                      aria-label={t(deskOsMsgs.todoDelete)}
                      className="text-xs text-slate-500 hover:text-rose-300"
                    >
                      {"×"}
                    </button>
                  </div>
                ))
              )}
            </div>
            {todos.some((item) => item.done) && (
              <div className="flex justify-end border-t border-white/[0.08] pt-2">
                <button
                  type="button"
                  onClick={onClearDoneTodos}
                  className="text-[11px] text-slate-400 hover:text-slate-100"
                >
                  {t(deskOsMsgs.todoClearDone)}
                </button>
              </div>
            )}
          </div>
        );

      case "pomodoro":
        return (
          <div className="flex flex-1 flex-col justify-between gap-3">
            <div className="py-1 text-center font-mono text-4xl font-semibold tracking-tight tabular-nums text-white">
              {formatCountdown(timerSeconds)}
            </div>
            <div className="flex flex-wrap items-center justify-center gap-1">
              {TIMER_PRESETS.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => onSelectTimerDuration(m)}
                  className={`rounded-lg px-2.5 py-1 font-mono text-[11px] tabular-nums transition-colors ${
                    timerDurationMin === m
                      ? "bg-white/[0.16] text-white"
                      : "text-slate-400 hover:bg-white/[0.07] hover:text-slate-100"
                  }`}
                >
                  {t(deskOsMsgs.pomoMinutesShort, { m })}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onToggleTimer}
                className="flex-1 whitespace-nowrap rounded-lg border border-sky-400/45 bg-sky-500/22 py-1.5 text-xs font-medium text-white hover:bg-sky-500/32"
              >
                {timerRunning ? t(deskOsMsgs.pomoPause) : t(deskOsMsgs.pomoStart)}
              </button>
              <button
                type="button"
                onClick={onResetTimer}
                className="whitespace-nowrap rounded-lg border border-white/14 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/[0.08] hover:text-white"
              >
                {t(deskOsMsgs.pomoReset)}
              </button>
            </div>
            <div className="flex flex-col gap-1.5 border-t border-white/[0.08] pt-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10.5px] font-medium text-slate-400">
                  {t(deskOsMsgs.soundTitle)}
                </span>
                <span className="font-mono text-[10px] tabular-nums text-slate-500">
                  {`${Math.round(focusVolume * 100)}%`}
                </span>
              </div>
              <div className="grid grid-cols-4 gap-1">
                {focusSoundOptions.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => onChangeFocusSound?.(opt.id)}
                    className={`rounded-md px-1.5 py-1 text-[10.5px] font-medium transition-colors ${
                      focusSound === opt.id
                        ? "border border-sky-400/45 bg-sky-500/22 text-white"
                        : "border border-white/[0.06] bg-white/[0.03] text-slate-400 hover:bg-white/[0.08] hover:text-slate-100"
                    }`}
                    data-testid={`desk-os-sound-${opt.id}`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={focusVolume}
                aria-label={t(deskOsMsgs.soundVolumeAria)}
                onChange={(e) => onChangeFocusVolume?.(Number.parseFloat(e.target.value))}
                className="h-1.5 w-full cursor-pointer accent-sky-400"
                data-testid="desk-os-sound-volume"
              />
            </div>
          </div>
        );

      case "notes":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="inline-flex rounded-lg bg-white/[0.06] p-0.5">
                <button
                  type="button"
                  onClick={() => setNotesTab("write")}
                  className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors ${
                    notesTab === "write" ? "bg-white/[0.16] text-white" : "text-slate-400 hover:text-white"
                  }`}
                  data-testid="desk-os-notes-tab-write"
                >
                  {t(deskOsMsgs.notesWrite)}
                </button>
                <button
                  type="button"
                  onClick={() => setNotesTab("preview")}
                  className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors ${
                    notesTab === "preview" ? "bg-white/[0.16] text-white" : "text-slate-400 hover:text-white"
                  }`}
                  data-testid="desk-os-notes-tab-preview"
                >
                  {t(deskOsMsgs.notesPreview)}
                </button>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={!notes}
                  onClick={handleCopyNotes}
                  className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[10.5px] text-slate-300 hover:bg-white/[0.1] hover:text-white disabled:opacity-40"
                  data-testid="desk-os-notes-copy"
                >
                  {notesCopied ? t(deskOsMsgs.notesCopied) : t(deskOsMsgs.notesCopy)}
                </button>
                <button
                  type="button"
                  disabled={!notes}
                  onClick={handleExportNotesMd}
                  className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[10.5px] text-slate-300 hover:bg-white/[0.1] hover:text-white disabled:opacity-40"
                  data-testid="desk-os-notes-export"
                >
                  {t(deskOsMsgs.notesExport)}
                </button>
              </div>
            </div>

            {notesTab === "write" ? (
              <textarea
                value={notes}
                onChange={(e) => onChangeNotes(e.target.value)}
                placeholder={t(deskOsMsgs.notesPh)}
                className="min-h-[150px] flex-1 resize-none rounded-xl border border-white/10 bg-white/[0.04] p-2.5 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                data-testid="desk-os-notes-textarea"
              />
            ) : (
              <div
                className="min-h-[150px] flex-1 overflow-y-auto rounded-xl border border-white/10 bg-white/[0.03] p-2.5"
                data-testid="desk-os-notes-preview-pane"
              >
                <DeskQuickNotesMarkdown
                  content={notes}
                  emptyLabel={t(deskOsMsgs.notesPreviewEmpty)}
                />
              </div>
            )}

            <div className="text-right font-mono text-[10px] tabular-nums text-slate-500">
              {t(deskOsMsgs.notesChars, { n: notes.length })}
            </div>
          </div>
        );

      case "sessions":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto">
            {bots.length === 0 && knownThreads.length === 0 ? (
              <p className="py-6 text-center text-[11px] text-slate-500">
                {t(deskOsMsgs.sessEmpty)}
              </p>
            ) : (
              <>
                {bots.slice(0, 4).map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => onOpenAiChat(b)}
                    className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-2 text-left transition-colors hover:bg-white/[0.08]"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-medium text-slate-100">{b.name}</div>
                      <div className="truncate text-[10.5px] text-slate-400">
                        {b.activeTask?.title || `${b.kind} · ${b.repo || "workspace"}`}
                      </div>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-sky-300">
                      {t(deskOsMsgs.sessOpen)}
                    </span>
                  </button>
                ))}
                {knownThreads.slice(0, 3).map((th) => (
                  <button
                    key={th.id}
                    type="button"
                    onClick={() => onOpenThreadChat(th)}
                    className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-2 text-left transition-colors hover:bg-white/[0.08]"
                  >
                    <span className="truncate text-xs text-slate-200">
                      {th.jiraKey ? `${th.jiraKey} · ${th.title}` : th.title}
                    </span>
                    {(th.openBlockerCount ?? 0) > 0 && (
                      <span className="shrink-0 font-mono text-[10px] tabular-nums text-amber-300">
                        {`${th.openBlockerCount}!`}
                      </span>
                    )}
                  </button>
                ))}
              </>
            )}
          </div>
        );

      case "git_commits":
        return (
          <VRGitCommitFeedWidgetBody
            bots={bots}
            onSelectBot={onOpenAiChat}
            onOpenJiraKey={onOpenCommitJiraKey}
          />
        );

      case "snippets":
        return (
          <VRCommandSnippetsWidgetBody
            snippets={commandSnippets}
            onChangeSnippets={(next) => onChangeCommandSnippets?.(next)}
            onNotify={onNotify}
          />
        );

      case "standup":
        return (
          <VRStandupWidgetBody
            userName={displayUserName}
            companyTasks={companyTasks}
            gates={gates}
            standupNotes={effectiveStandupNotes}
            onChangeStandupNotes={(next) => onChangeStandupNotes?.(next)}
            onNotify={onNotify}
          />
        );
    }
  };

  const renderCustomBody = (def: CustomWidgetDefinition) => {
    if (def.kind === "metric_card") {
      const value = def.metricValue ?? 0;
      return (
        <div className="flex flex-1 flex-col justify-between gap-3">
          <div className="flex items-baseline gap-2 pt-2">
            <span className="font-mono text-4xl font-semibold tracking-tight tabular-nums text-white">
              {value}
            </span>
            {def.metricUnit && (
              <span className="text-xs font-medium text-slate-300">{def.metricUnit}</span>
            )}
            {typeof def.metricTarget === "number" && def.metricTarget > 0 && (
              <span className="font-mono text-xs tabular-nums text-slate-500">
                {`/ ${def.metricTarget}`}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 border-t border-white/[0.08] pt-2.5">
            <button
              type="button"
              onClick={() =>
                onUpdateCustomWidgetDef(def.id, (prev) => ({
                  ...prev,
                  metricValue: (prev.metricValue ?? 0) - 1,
                }))
              }
              className="flex-1 rounded-lg border border-white/12 bg-white/[0.04] py-1 text-xs font-medium text-slate-200 hover:bg-white/[0.1]"
            >
              {"− 1"}
            </button>
            <button
              type="button"
              onClick={() =>
                onUpdateCustomWidgetDef(def.id, (prev) => ({
                  ...prev,
                  metricValue: (prev.metricValue ?? 0) + 1,
                }))
              }
              className="flex-1 rounded-lg border border-sky-400/40 bg-sky-500/20 py-1 text-xs font-medium text-sky-50 hover:bg-sky-500/30"
            >
              {"+ 1"}
            </button>
          </div>
        </div>
      );
    }

    if (def.kind === "checklist_custom") {
      const items = def.items ?? [];
      return (
        <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto">
          {items.length === 0 ? (
            <p className="py-4 text-center text-[11px] text-slate-500">
              {t(deskOsMsgs.customEmptyList)}
            </p>
          ) : (
            items.map((item) => (
              <label
                key={item.id}
                className="flex cursor-pointer items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-white/[0.05]"
              >
                <input
                  type="checkbox"
                  checked={item.done}
                  onChange={() =>
                    onUpdateCustomWidgetDef(def.id, (prev) => ({
                      ...prev,
                      items: (prev.items ?? []).map((x) =>
                        x.id === item.id ? { ...x, done: !x.done } : x,
                      ),
                    }))
                  }
                  className="h-3.5 w-3.5 accent-sky-400"
                />
                <span
                  className={`min-w-0 flex-1 truncate text-xs ${
                    item.done ? "text-slate-500 line-through" : "text-slate-200"
                  }`}
                >
                  {item.text}
                </span>
              </label>
            ))
          )}
        </div>
      );
    }

    if (def.kind === "link_board") {
      const links = def.links ?? [];
      return (
        <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto">
          {links.length === 0 ? (
            <p className="py-4 text-center text-[11px] text-slate-500">
              {t(deskOsMsgs.customEmptyLinks)}
            </p>
          ) : (
            links.map((lk) => {
              const safe = sanitizeSafeHttpUrl(lk.url);
              if (!safe) return null;
              return (
                <a
                  key={lk.id}
                  href={safe}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-1.5 text-xs text-sky-200 hover:bg-white/[0.08]"
                >
                  <span className="truncate">{lk.label}</span>
                  <span className="shrink-0 text-[10px] text-slate-400">{"↗"}</span>
                </a>
              );
            })
          )}
        </div>
      );
    }

    const safeEmbed = def.embedUrl ? sanitizeSafeHttpUrl(def.embedUrl) : null;
    return safeEmbed ? (
      <div className="min-h-[180px] flex-1 overflow-hidden rounded-xl border border-white/10 bg-black/40">
        <iframe
          title={def.title}
          src={safeEmbed}
          sandbox="allow-scripts allow-same-origin allow-forms allow-popups"
          className="h-full w-full border-0"
        />
      </div>
    ) : (
      <div className="flex flex-1 items-center justify-center text-xs text-slate-500">
        {t(deskOsMsgs.customInvalidUrl)}
      </div>
    );
  };

  const getWidgetTitle = (widget: HomePinnedWidget): { title: string; subtitle: string } => {
    if (widget.kind === "builtin" && widget.builtInId) {
      const meta = getBuiltInWidgetMeta(widget.builtInId);
      if (widget.builtInId === "checklist") {
        return {
          title: meta.title,
          subtitle: t(deskOsMsgs.wCheckCount, { open: openTodosCount, total: todos.length }),
        };
      }
      if (widget.builtInId === "priority_queue") {
        return {
          title: meta.title,
          subtitle: t(deskOsMsgs.wPqCount, { items: priorityQueue.length, gates: gates.length }),
        };
      }
      return meta;
    }
    const def = widget.customDefId ? customDefMap.get(widget.customDefId) : undefined;
    return {
      title: def?.title ?? t(deskOsMsgs.customDefaultTitle),
      subtitle: def?.description || t(deskOsMsgs.customDefaultSub),
    };
  };

  return (
    <div
      className={`relative flex min-h-0 flex-1 flex-col overflow-hidden transition-colors duration-300 ${wallpaperMeta.backdropClass}`}
      data-testid="desk-os-home-screen"
    >
      {/* Scrollable Desktop Widget Area */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-24 pt-3.5 md:px-6">
        <div className="mx-auto flex max-w-7xl flex-col gap-4">
          {/* Desktop Top Summary & Widget Controls */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold tracking-tight text-white">
                {t(deskOsMsgs.greeting, { name: displayUserName })}
              </h2>
              <p className="font-mono text-[11px] tabular-nums text-slate-400">
                {editMode
                  ? t(deskOsMsgs.homeHintEdit, { clock: clockText })
                  : t(deskOsMsgs.homeHintView, { clock: clockText, n: homeConfig.widgets.length })}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {editMode && (
                <>
                  {/* Wallpaper Swatches (shown in edit mode to reduce normal header clutter) */}
                  <div
                    className="flex items-center gap-1.5 rounded-lg border border-white/[0.12] bg-[#0b1324]/75 px-2.5 py-1.5 backdrop-blur-xl"
                    aria-label={t(deskOsMsgs.wallpaperAria)}
                  >
                    {HOME_WALLPAPERS.map((wp) => {
                      const selected = homeConfig.wallpaper === wp.id;
                      return (
                        <button
                          key={wp.id}
                          type="button"
                          title={wp.label}
                          aria-label={wp.label}
                          onClick={() => onChangeHomeConfig((prev) => setHomeWallpaper(prev, wp.id))}
                          className={`h-4 w-4 rounded-full bg-gradient-to-br transition-transform ${wp.previewClass} ${
                            selected ? "scale-110 ring-2 ring-white/85" : "opacity-65 hover:opacity-100"
                          }`}
                          data-testid={`desk-os-wallpaper-${wp.id}`}
                        />
                      );
                    })}
                  </div>

                  <button
                    type="button"
                    onClick={() => onChangeHomeConfig(() => DEFAULT_HOME_DESKTOP_CONFIG)}
                    className="shrink-0 whitespace-nowrap rounded-lg border border-white/14 bg-white/[0.06] px-3 py-1.5 text-xs font-medium text-slate-200 backdrop-blur-xl hover:bg-white/[0.12]"
                    data-testid="desk-os-home-reset"
                  >
                    {t(deskOsMsgs.resetDefault)}
                  </button>
                </>
              )}

              <button
                type="button"
                onClick={() => {
                  setEditMode((v) => !v);
                  setDraggedWidgetId(null);
                  setDragOverWidgetId(null);
                }}
                className={`shrink-0 whitespace-nowrap rounded-lg border px-3 py-1.5 text-xs font-medium backdrop-blur-xl transition-colors ${
                  editMode
                    ? "border-amber-300/60 bg-amber-400/20 text-amber-50"
                    : "border-white/14 bg-[#0b1324]/65 text-slate-100 hover:bg-white/[0.1]"
                }`}
                data-testid="desk-os-home-edit-toggle"
              >
                {editMode ? t(deskOsMsgs.doneBtn) : t(deskOsMsgs.customizeBtn)}
              </button>

              <button
                type="button"
                onClick={() => openUnifiedWidgetPicker("catalog")}
                className="shrink-0 whitespace-nowrap rounded-lg border border-sky-400/50 bg-sky-500/25 px-3 py-1.5 text-xs font-medium text-white backdrop-blur-xl transition-colors hover:bg-sky-500/35"
                data-testid="desk-os-open-widget-picker"
              >
                {t(deskOsMsgs.pinWidgetBtn)}
              </button>
            </div>
          </div>

          {/* Today Triage Band (10-second dev orientation) */}
          <section
            data-testid="desk-os-today-triage"
            className="rounded-2xl border border-white/[0.11] bg-[#0b1324]/72 p-4 backdrop-blur-xl"
          >
            <div className={`flex flex-wrap items-center justify-between gap-2 ${triageCollapsed ? "" : "mb-3 border-b border-white/[0.08] pb-2.5"}`}>
              <div className="flex items-center gap-2">
                <h3 className="text-[13px] font-semibold tracking-tight text-white">
                  {t(deskOsMsgs.triageTitle)}
                </h3>
                <span className="font-mono text-[11px] tabular-nums text-slate-400">
                  {`${gates.length + failedTasksCount} ${t(deskOsMsgs.triageColAction).toLowerCase()} · ${activeTasksCount} ${t(deskOsMsgs.triageColActive).toLowerCase()}`}
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setTriageCollapsed((prev) => {
                      const next = !prev;
                      try {
                        window.localStorage.setItem("agentos.deskos.triage_collapsed.v1", next ? "1" : "0");
                      } catch {
                        /* ignore */
                      }
                      return next;
                    });
                  }}
                  aria-expanded={!triageCollapsed}
                  data-testid="desk-os-triage-toggle"
                  className="shrink-0 whitespace-nowrap rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-slate-300 transition-colors hover:bg-white/[0.09] hover:text-white"
                >
                  {triageCollapsed ? t(deskOsMsgs.triageExpand) : t(deskOsMsgs.triageCollapse)}
                </button>
                <button
                  type="button"
                  onClick={onOpenWorkScreen}
                  className="shrink-0 whitespace-nowrap rounded-lg border border-white/12 bg-white/[0.05] px-2.5 py-1 text-[11px] font-medium text-slate-200 transition-colors hover:bg-white/[0.1] hover:text-white"
                >
                  {t(deskOsMsgs.tabWork)}
                </button>
              </div>
            </div>

            {!triageCollapsed && (
            <div data-testid="desk-os-triage-body" className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              {/* Column 1: Action required (Gates + Failed + Blocked) */}
              <div className="min-w-0 space-y-2">
                <div className="text-[11px] font-semibold text-amber-300 tabular-nums">
                  {`${t(deskOsMsgs.triageColAction)} (${gates.length + failedTasksCount + blockedBotsCount})`}
                </div>
                {gates.length === 0 && failedTasksCount === 0 && blockedBotsCount === 0 ? (
                  <p className="py-1 text-[11.5px] text-slate-400">{t(deskOsMsgs.triageClear)}</p>
                ) : (
                  <div className="divide-y divide-white/[0.06]">
                    {gates.slice(0, 3).map((gate) => {
                      const isBusy = Boolean(resolvingGateIds[gate.gateId]);
                      return (
                        <div key={gate.gateId} className="flex items-start justify-between gap-2 py-2">
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-xs font-medium text-slate-100">
                              {gate.question}
                            </div>
                            <div className="text-[11px] text-amber-300/90">
                              {`${t(deskOsMsgs.triageTagGate)}${gate.botName ? ` · ${gate.botName}` : ""}`}
                            </div>
                          </div>
                          {onResolveGate && (
                            <div className="flex shrink-0 items-center gap-1">
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleInlineGateDecision(gate, "approve")}
                                className="whitespace-nowrap rounded-md border border-emerald-400/40 bg-emerald-500/20 px-2 py-1 text-[10.5px] font-medium text-emerald-100 hover:bg-emerald-500/30 disabled:opacity-45"
                              >
                                {t(deskOsMsgs.triageApprove)}
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleInlineGateDecision(gate, "reject")}
                                className="whitespace-nowrap rounded-md border border-rose-400/35 bg-rose-500/15 px-2 py-1 text-[10.5px] font-medium text-rose-100 hover:bg-rose-500/25 disabled:opacity-45"
                              >
                                {t(deskOsMsgs.triageReject)}
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                    {companyTasks
                      .filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed")
                      .slice(0, 2)
                      .map((tk) => {
                        const targetBot = (tk.botId ? botById.get(tk.botId) : undefined) ?? bots[0];
                        return (
                          <div key={tk.taskId} className="flex items-start justify-between gap-2 py-2">
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-medium text-slate-100">
                                {tk.title || tk.taskId}
                              </div>
                              <div className="text-[11px] text-rose-300">
                                {`${t(deskOsMsgs.triageTagFailed)}${targetBot?.repo ? ` · ${targetBot.repo}` : ""}`}
                              </div>
                            </div>
                            <div className="flex shrink-0 items-center gap-1">
                              {onTaskAction && (
                                <button
                                  type="button"
                                  onClick={() => void onTaskAction("retry", tk)}
                                  className="whitespace-nowrap rounded-md border border-sky-400/35 bg-sky-500/18 px-2 py-1 text-[10.5px] font-medium text-sky-100 hover:bg-sky-500/28"
                                >
                                  {t(deskOsMsgs.triageRetry)}
                                </button>
                              )}
                              {targetBot && (
                                <button
                                  type="button"
                                  onClick={() => onOpenAiChat(targetBot)}
                                  className="whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[10.5px] text-slate-200 hover:bg-white/[0.1]"
                                >
                                  {t(deskOsMsgs.triageOpen)}
                                </button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    {bots
                      .filter((b) => b.status === "blocked")
                      .slice(0, 2)
                      .map((b) => (
                        <div key={b.id} className="flex items-start justify-between gap-2 py-2">
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-xs font-medium text-slate-100">{b.name}</div>
                            <div className="text-[11px] text-amber-300">
                              {`${t(deskOsMsgs.triageTagBlocked)}${b.repo ? ` · ${b.repo}` : ""}`}
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() => onOpenAiChat(b)}
                            className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[10.5px] text-slate-200 hover:bg-white/[0.1]"
                          >
                            {t(deskOsMsgs.triageOpen)}
                          </button>
                        </div>
                      ))}
                  </div>
                )}
              </div>

              {/* Column 2: Active / In progress */}
              <div className="min-w-0 space-y-2 border-t border-white/[0.08] pt-3 lg:border-l lg:border-t-0 lg:pl-4 lg:pt-0">
                <div className="text-[11px] font-semibold text-sky-300 tabular-nums">
                  {`${t(deskOsMsgs.triageColActive)} (${activeTasksCount})`}
                </div>
                {activeTasksCount === 0 ? (
                  <p className="py-1 text-[11.5px] text-slate-400">{t(deskOsMsgs.triageNoActive)}</p>
                ) : (
                  <div className="divide-y divide-white/[0.06]">
                    {companyTasks
                      .filter((tk) => normalizeDeskTaskBucket(tk.status) === "active")
                      .slice(0, 4)
                      .map((tk) => {
                        const targetBot = (tk.botId ? botById.get(tk.botId) : undefined) ?? bots[0];
                        return (
                          <div key={tk.taskId} className="flex items-center justify-between gap-2 py-2">
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-medium text-slate-100">
                                {tk.title || tk.taskId}
                              </div>
                              <div className="text-[11px] text-slate-400">
                                {`${t(deskOsMsgs.triageTagActive)}${targetBot?.repo ? ` · ${targetBot.repo}` : ""}`}
                              </div>
                            </div>
                            {targetBot && (
                              <button
                                type="button"
                                onClick={() => onOpenAiChat(targetBot)}
                                className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[10.5px] text-slate-200 hover:bg-white/[0.1]"
                              >
                                {t(deskOsMsgs.triageOpen)}
                              </button>
                            )}
                          </div>
                        );
                      })}
                  </div>
                )}
              </div>

              {/* Column 3: Next / Queued */}
              <div className="min-w-0 space-y-2 border-t border-white/[0.08] pt-3 lg:border-l lg:border-t-0 lg:pl-4 lg:pt-0">
                <div className="text-[11px] font-semibold text-slate-300 tabular-nums">
                  {`${t(deskOsMsgs.triageColNext)} (${companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "queued").length})`}
                </div>
                {companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "queued").length === 0 ? (
                  <p className="py-1 text-[11.5px] text-slate-400">{t(deskOsMsgs.triageNoNext)}</p>
                ) : (
                  <div className="divide-y divide-white/[0.06]">
                    {companyTasks
                      .filter((tk) => normalizeDeskTaskBucket(tk.status) === "queued")
                      .slice(0, 4)
                      .map((tk) => {
                        const targetBot = (tk.botId ? botById.get(tk.botId) : undefined) ?? bots[0];
                        return (
                          <div key={tk.taskId} className="flex items-center justify-between gap-2 py-2">
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-medium text-slate-100">
                                {tk.title || tk.taskId}
                              </div>
                              <div className="text-[11px] text-slate-400">
                                {`${t(deskOsMsgs.triageTagQueued)}${targetBot?.repo ? ` · ${targetBot.repo}` : ""}`}
                              </div>
                            </div>
                            {targetBot && (
                              <button
                                type="button"
                                onClick={() => onOpenAiChat(targetBot)}
                                className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[10.5px] text-slate-200 hover:bg-white/[0.1]"
                              >
                                {t(deskOsMsgs.triageOpen)}
                              </button>
                            )}
                          </div>
                        );
                      })}
                  </div>
                )}
              </div>
            </div>
            )}
          </section>

          {/* Translucent Widget Grid (12 Columns) */}
          {homeConfig.widgets.length === 0 ? (
            <div className="flex min-h-[260px] flex-col items-center justify-center gap-3 rounded-[24px] border border-dashed border-white/18 bg-[#0b1324]/55 p-8 text-center backdrop-blur-2xl">
              <p className="text-sm font-medium text-slate-200">{t(deskOsMsgs.homeEmpty)}</p>
              <button
                type="button"
                onClick={() => openUnifiedWidgetPicker("catalog")}
                className="rounded-full border border-sky-400/50 bg-sky-500/25 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-500/35"
              >
                {t(deskOsMsgs.homeEmptyCta)}
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-12 gap-4" data-testid="desk-os-home-widget-grid">
              {homeConfig.widgets.map((widget, idx) => {
                const customDef =
                  widget.kind === "custom" && widget.customDefId
                    ? customDefMap.get(widget.customDefId)
                    : undefined;
                if (widget.kind === "custom" && !customDef) return null;

                const headerMeta = getWidgetTitle(widget);
                const spanClass = getHomeWidgetSpanClass(widget.size);
                const isDragSource = draggedWidgetId === widget.id;
                const isDragTarget = dragOverWidgetId === widget.id && draggedWidgetId !== widget.id;

                return (
                  <article
                    key={widget.id}
                    draggable={editMode}
                    onDragStart={(e) => {
                      if (!editMode) return;
                      setDraggedWidgetId(widget.id);
                      e.dataTransfer.effectAllowed = "move";
                      e.dataTransfer.setData("text/plain", widget.id);
                    }}
                    onDragOver={(e) => {
                      if (!editMode) return;
                      const src = draggedWidgetId;
                      if (src && src === widget.id) return;
                      e.preventDefault();
                      e.dataTransfer.dropEffect = "move";
                      if (dragOverWidgetId !== widget.id) {
                        setDragOverWidgetId(widget.id);
                      }
                    }}
                    onDragLeave={() => {
                      setDragOverWidgetId((cur) => (cur === widget.id ? null : cur));
                    }}
                    onDrop={(e) => {
                      if (!editMode) return;
                      e.preventDefault();
                      const src = draggedWidgetId || e.dataTransfer.getData("text/plain");
                      if (src && src !== widget.id) {
                        onChangeHomeConfig((prev) => reorderHomeWidget(prev, src, widget.id));
                      }
                      setDraggedWidgetId(null);
                      setDragOverWidgetId(null);
                    }}
                    onDragEnd={() => {
                      setDraggedWidgetId(null);
                      setDragOverWidgetId(null);
                    }}
                    className={`flex min-h-[245px] flex-col rounded-[22px] border bg-[#0b1324]/72 p-4 shadow-[0_18px_40px_rgba(2,6,23,0.45)] backdrop-blur-2xl transition-all ${spanClass} ${
                      isDragTarget
                        ? "scale-[1.01] border-sky-400/80 ring-2 ring-sky-400/60"
                        : "border-white/[0.13]"
                    } ${isDragSource ? "opacity-55" : ""} ${editMode ? "cursor-grab active:cursor-grabbing" : ""}`}
                    data-testid={`desk-os-widget-${widget.id}`}
                    data-widget-size={widget.size}
                  >
                    <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <h3 className="truncate text-[13px] font-semibold tracking-tight text-white">
                          {headerMeta.title}
                        </h3>
                        <p className="truncate text-[11px] text-slate-400">{headerMeta.subtitle}</p>
                      </div>

                      {editMode && (
                        <div className="flex shrink-0 flex-wrap items-center gap-1">
                          <div className="inline-flex rounded-lg bg-white/[0.06] p-0.5">
                            {WIDGET_SIZES.map((s) => (
                              <button
                                key={s}
                                type="button"
                                onClick={() =>
                                  onChangeHomeConfig((prev) => resizeHomeWidget(prev, widget.id, s))
                                }
                                className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                                  widget.size === s
                                    ? "bg-white/[0.2] text-white"
                                    : "text-slate-400 hover:text-white"
                                }`}
                                data-testid={`desk-os-widget-size-${widget.id}-${s}`}
                              >
                                {s}
                              </button>
                            ))}
                          </div>
                          {customDef && (
                            <button
                              type="button"
                              onClick={() => openEditCustomWidget(customDef)}
                              aria-label={t(deskOsMsgs.editWidget, { title: headerMeta.title })}
                              title={t(deskOsMsgs.pickerEditShort)}
                              className="rounded-lg bg-white/[0.06] px-1.5 py-0.5 text-[10.5px] font-medium text-sky-200 hover:bg-sky-500/25"
                              data-testid={`desk-os-widget-edit-${widget.id}`}
                            >
                              {t(deskOsMsgs.pickerEditShort)}
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={idx === 0}
                            onClick={() =>
                              onChangeHomeConfig((prev) => moveHomeWidget(prev, widget.id, -1))
                            }
                            aria-label={t(deskOsMsgs.moveLeft)}
                            className="flex h-6 w-6 items-center justify-center rounded-lg bg-white/[0.06] text-xs text-slate-300 hover:bg-white/[0.14] disabled:opacity-35"
                            data-testid={`desk-os-widget-move-left-${widget.id}`}
                          >
                            {"←"}
                          </button>
                          <button
                            type="button"
                            disabled={idx === homeConfig.widgets.length - 1}
                            onClick={() =>
                              onChangeHomeConfig((prev) => moveHomeWidget(prev, widget.id, 1))
                            }
                            aria-label={t(deskOsMsgs.moveRight)}
                            className="flex h-6 w-6 items-center justify-center rounded-lg bg-white/[0.06] text-xs text-slate-300 hover:bg-white/[0.14] disabled:opacity-35"
                            data-testid={`desk-os-widget-move-right-${widget.id}`}
                          >
                            {"→"}
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              onChangeHomeConfig((prev) => removeHomeWidget(prev, widget.id))
                            }
                            aria-label={t(deskOsMsgs.removeWidget, { title: headerMeta.title })}
                            className="flex h-6 w-6 items-center justify-center rounded-lg bg-rose-500/20 text-xs font-semibold text-rose-200 hover:bg-rose-500/35"
                            data-testid={`desk-os-widget-remove-${widget.id}`}
                          >
                            {"−"}
                          </button>
                        </div>
                      )}
                    </div>

                    {widget.kind === "builtin" && widget.builtInId
                      ? renderBuiltInBody(widget.builtInId)
                      : customDef
                        ? renderCustomBody(customDef)
                        : null}
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Centered Floating App Dock */}
      <nav
        aria-label={t(deskOsMsgs.dockAria)}
        className="pointer-events-auto sticky bottom-3 z-30 mx-auto mb-3 flex w-fit max-w-[calc(100%-24px)] items-center gap-2.5 overflow-x-auto rounded-[22px] border border-white/[0.16] bg-[#0b1324]/78 px-3 py-2 shadow-[0_22px_50px_rgba(2,6,23,0.72)] backdrop-blur-2xl"
        data-testid="desk-os-macos-dock"
      >
        {dockApps.map((app) => (
          <button
            key={app.id}
            type="button"
            onClick={app.onClick}
            title={app.label}
            aria-label={app.label}
            className="group relative flex shrink-0 flex-col items-center gap-1 rounded-xl px-1.5 py-0.5 transition-transform duration-150 hover:-translate-y-1"
            data-testid={`desk-os-${app.id}`}
          >
            <div
              className={`relative flex h-11 w-11 items-center justify-center rounded-[14px] bg-gradient-to-br shadow-lg ring-1 ring-white/20 transition-transform group-hover:scale-105 ${app.surfaceClass}`}
            >
              {app.icon}
              {app.badge > 0 && (
                <span
                  className="absolute -right-1.5 -top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[10px] font-bold tabular-nums text-white shadow ring-2 ring-[#0b1324]"
                  data-testid={`desk-os-badge-${app.id}`}
                >
                  {app.badge}
                </span>
              )}
            </div>
            <span className="max-w-[76px] truncate text-[10px] font-medium text-slate-300 group-hover:text-white">
              {app.label}
            </span>
            <span
              className={`h-1 w-1 rounded-full ${
                app.active ? "bg-white/85" : "bg-transparent"
              }`}
            />
          </button>
        ))}
      </nav>

      {/* Widget Gallery & Custom Widget Create/Edit Modal */}
      {pickerOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
          onClick={closeWidgetPicker}
          data-testid="desk-os-widget-picker"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-[24px] border border-white/[0.15] bg-[#0c1426]/95 shadow-2xl backdrop-blur-2xl"
          >
            <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3.5">
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-xl bg-white/[0.06] p-0.5">
                  <button
                    type="button"
                    onClick={() => {
                      resetCustomForm();
                      setPickerTab("catalog");
                    }}
                    className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                      pickerTab === "catalog" ? "bg-white/[0.16] text-white" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {t(deskOsMsgs.pickerCatalogTab)}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (!editingCustomId) {
                        resetCustomForm();
                      }
                      setPickerTab("custom");
                    }}
                    className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                      pickerTab === "custom" ? "bg-white/[0.16] text-white" : "text-slate-400 hover:text-white"
                    }`}
                    data-testid="desk-os-custom-tab"
                  >
                    {editingCustomId ? t(deskOsMsgs.pickerEditTab) : t(deskOsMsgs.pickerCreateTab)}
                  </button>
                </div>
              </div>

              <button
                type="button"
                onClick={closeWidgetPicker}
                aria-label={t(deskOsMsgs.pickerCloseAria)}
                className="rounded-lg px-2 py-1 text-sm text-slate-400 hover:bg-white/[0.08] hover:text-white"
              >
                {"×"}
              </button>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-5">
              {pickerTab === "catalog" ? (
                <div className="flex flex-col gap-6">
                  <div>
                    <div className="mb-2.5 flex items-center justify-between">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        {t(deskOsMsgs.pickerSysHeading)}
                      </h4>
                      <span className="text-[11px] text-slate-500">
                        {t(deskOsMsgs.pickerPinnedCount, { n: homeConfig.widgets.length })}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {HOME_WIDGET_CATALOG.map((item) => {
                        const meta = getBuiltInWidgetMeta(item.builtInId);
                        const pinned = homeConfig.widgets.find(
                          (w) => w.kind === "builtin" && w.builtInId === item.builtInId,
                        );
                        return (
                          <div
                            key={item.builtInId}
                            className="flex items-center justify-between gap-3 rounded-2xl border border-white/[0.1] bg-white/[0.04] p-3"
                          >
                            <div className="min-w-0">
                              <div className="truncate text-xs font-semibold text-white">
                                {meta.title}
                              </div>
                              <div className="truncate text-[11px] text-slate-400">
                                {meta.subtitle}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                onChangeHomeConfig((prev) =>
                                  pinned
                                    ? removeHomeWidget(prev, pinned.id)
                                    : pinHomeBuiltInWidget(prev, item.builtInId),
                                );
                              }}
                              className={`shrink-0 whitespace-nowrap rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                                pinned
                                  ? "border border-white/14 bg-white/[0.08] text-slate-200 hover:bg-rose-500/20 hover:text-rose-100"
                                  : "border border-sky-400/45 bg-sky-500/25 text-white hover:bg-sky-500/35"
                              }`}
                              data-testid={`desk-os-pin-builtin-${item.builtInId}`}
                            >
                              {pinned ? t(deskOsMsgs.pickerUnpinHome) : t(deskOsMsgs.pickerPinHome)}
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  <div>
                    <div className="mb-2.5 flex items-center justify-between">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        {t(deskOsMsgs.pickerCustomHeading, { n: customWidgetDefs.length })}
                      </h4>
                      <button
                        type="button"
                        onClick={() => {
                          resetCustomForm();
                          setPickerTab("custom");
                        }}
                        className="text-xs text-sky-300 hover:underline"
                      >
                        {t(deskOsMsgs.pickerCreateNewLink)}
                      </button>
                    </div>
                    {customWidgetDefs.length === 0 ? (
                      <div className="rounded-2xl border border-dashed border-white/14 p-4 text-center text-xs text-slate-400">
                        {t(deskOsMsgs.pickerCustomEmpty)}
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                        {customWidgetDefs.map((def) => {
                          const pinned = homeConfig.widgets.find(
                            (w) => w.kind === "custom" && w.customDefId === def.id,
                          );
                          return (
                            <div
                              key={def.id}
                              className="flex items-center justify-between gap-2 rounded-2xl border border-white/[0.1] bg-white/[0.04] p-3"
                            >
                              <div className="min-w-0">
                                <div className="truncate text-xs font-semibold text-white">
                                  {def.title}
                                </div>
                                <div className="text-[10.5px] text-slate-400">{def.kind}</div>
                              </div>
                              <div className="flex shrink-0 items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => openEditCustomWidget(def)}
                                  className="whitespace-nowrap rounded-lg border border-white/14 bg-white/[0.05] px-2 py-1 text-[11px] text-sky-200 hover:bg-sky-500/20"
                                  data-testid={`desk-os-edit-custom-${def.id}`}
                                >
                                  {t(deskOsMsgs.pickerEditShort)}
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    onChangeHomeConfig((prev) =>
                                      pinned
                                        ? removeHomeWidget(prev, pinned.id)
                                        : pinHomeCustomWidget(prev, def.id, "S"),
                                    )
                                  }
                                  className={`whitespace-nowrap rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                                    pinned
                                      ? "border border-white/14 bg-white/[0.08] text-slate-200 hover:bg-rose-500/20"
                                      : "border border-sky-400/45 bg-sky-500/25 text-white hover:bg-sky-500/35"
                                  }`}
                                  data-testid={`desk-os-pin-custom-${def.id}`}
                                >
                                  {pinned ? t(deskOsMsgs.pickerUnpinShort) : t(deskOsMsgs.pickerPinShort)}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    onChangeHomeConfig((prev) =>
                                      removeHomeWidget(prev, `hw_custom_${def.id}`),
                                    );
                                    onDeleteCustomWidgetDef(def.id);
                                  }}
                                  aria-label={t(deskOsMsgs.pickerDeleteForever, { title: def.title })}
                                  className="rounded-lg px-2 py-1 text-xs text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                                >
                                  {"×"}
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <form onSubmit={handleCreateCustomSubmit} className="flex flex-col gap-3.5">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      {t(deskOsMsgs.customFormName)}
                    </label>
                    <input
                      value={customTitle}
                      onChange={(e) => setCustomTitle(e.target.value)}
                      placeholder={t(deskOsMsgs.customFormNamePh)}
                      className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-3 py-2 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      data-testid="desk-os-custom-title"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      {t(deskOsMsgs.customFormKind)}
                    </label>
                    <select
                      value={customKind}
                      onChange={(e) => setCustomKind(e.target.value as CustomAddonKind)}
                      className="w-full rounded-xl border border-white/12 bg-[#0a1120] px-3 py-2 text-xs text-white outline-none focus:border-sky-400/60"
                      data-testid="desk-os-custom-kind"
                    >
                      <option value="metric_card">{t(deskOsMsgs.customKindMetric)}</option>
                      <option value="checklist_custom">{t(deskOsMsgs.customKindChecklist)}</option>
                      <option value="link_board">{t(deskOsMsgs.customKindLink)}</option>
                      <option value="embed_frame">{t(deskOsMsgs.customKindEmbed)}</option>
                    </select>
                  </div>

                  {customKind === "metric_card" && (
                    <div className="grid grid-cols-3 gap-2.5">
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          {t(deskOsMsgs.customMetricValue)}
                        </label>
                        <input
                          type="number"
                          value={customValue}
                          onChange={(e) => setCustomValue(e.target.value)}
                          className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-2.5 py-1.5 font-mono text-xs text-white outline-none focus:border-sky-400/60"
                          data-testid="desk-os-custom-value"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          {t(deskOsMsgs.customMetricUnit)}
                        </label>
                        <input
                          value={customUnit}
                          onChange={(e) => setCustomUnit(e.target.value)}
                          placeholder={t(deskOsMsgs.customMetricUnitPh)}
                          className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-2.5 py-1.5 text-xs text-white outline-none focus:border-sky-400/60"
                          data-testid="desk-os-custom-unit"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">
                          {t(deskOsMsgs.customMetricTarget)}
                        </label>
                        <input
                          type="number"
                          value={customTarget}
                          onChange={(e) => setCustomTarget(e.target.value)}
                          className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-2.5 py-1.5 font-mono text-xs text-white outline-none focus:border-sky-400/60"
                          data-testid="desk-os-custom-target"
                        />
                      </div>
                    </div>
                  )}

                  {customKind === "checklist_custom" && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        {t(deskOsMsgs.customChecklistLabel)}
                      </label>
                      <textarea
                        rows={4}
                        value={customLines}
                        onChange={(e) => setCustomLines(e.target.value)}
                        placeholder={t(deskOsMsgs.customChecklistPh)}
                        className="w-full rounded-xl border border-white/12 bg-white/[0.05] p-2.5 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      />
                    </div>
                  )}

                  {customKind === "link_board" && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        {t(deskOsMsgs.customLinksLabel)}
                      </label>
                      <textarea
                        rows={4}
                        value={customLines}
                        onChange={(e) => setCustomLines(e.target.value)}
                        placeholder={t(deskOsMsgs.customLinksPh)}
                        className="w-full rounded-xl border border-white/12 bg-white/[0.05] p-2.5 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      />
                    </div>
                  )}

                  {customKind === "embed_frame" && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        {t(deskOsMsgs.customEmbedLabel)}
                      </label>
                      <input
                        value={customEmbedUrl}
                        onChange={(e) => setCustomEmbedUrl(e.target.value)}
                        placeholder={t(deskOsMsgs.customEmbedPh)}
                        className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-3 py-2 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      />
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={closeWidgetPicker}
                      className="rounded-xl border border-white/12 px-4 py-2 text-xs text-slate-300 hover:bg-white/[0.08]"
                    >
                      {t(deskOsMsgs.customCancel)}
                    </button>
                    <button
                      type="submit"
                      className="rounded-xl border border-sky-400/50 bg-sky-500/25 px-4 py-2 text-xs font-medium text-white hover:bg-sky-500/35"
                      data-testid="desk-os-custom-submit"
                    >
                      {editingCustomId
                        ? t(deskOsMsgs.customSubmitSave)
                        : t(deskOsMsgs.customSubmitCreate)}
                    </button>
                  </div>
                </form>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
