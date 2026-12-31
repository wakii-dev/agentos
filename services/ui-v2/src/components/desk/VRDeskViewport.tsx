/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { SessionPanel } from "@/components/company/SessionPanel";
import { sendChat, type Me, type TicketBoardRow, type WatchFinding } from "@/lib/session";
import { isRiskyTerminalCommand, normalizeDeskTaskBucket, type DeskPanelItem, type DeskState } from "@/lib/devDesk";
import {
  DEFAULT_VR_DESK_CONFIG,
  VRDeskController,
  loadVRDeskConfig,
  saveVRDeskConfig,
  type DeskFinishId,
  type VRCameraPresetId,
  type VRDeskCustomConfig,
  type VREnvironmentId,
  type VRScreenLayoutId,
} from "./vrDeskScene";
import type { SpatialScreenData } from "./vrDeskTextures";
import {
  buildPriorityQueue,
  clampWindowLayout,
  createDefaultWindowLayout,
  DEFAULT_QUICK_PROMPTS,
  DEFAULT_USER_PREFS,
  deleteRemoteDeskProfile,
  expandQuickPrompt,
  fetchRemoteDeskProfile,
  formatCountdown,
  formatElapsedCompact,
  getAutoEnvironmentByHour,
  loadDeskNotes,
  loadDeskTodos,
  loadLocalProfileUpdatedAt,
  loadQuickPrompts,
  loadUserPreferences,
  loadWindowLayout,
  loadWorkspacePresets,
  pushRemoteDeskProfile,
  saveDeskNotes,
  saveDeskTodos,
  saveLocalProfileUpdatedAt,
  saveQuickPrompts,
  saveUserPreferences,
  saveWindowLayout,
  saveWorkspacePresets,
  type AlertSeverity,
  type DeskQuickPrompt,
  type DeskTodoItem,
  type DeskUserPreferences,
  type DeskUserProfileBundle,
  type DeskWindowLayout,
  type DeskWindowSlotId,
  type VRDeskWorkspacePreset,
} from "./vrDeskTools";
import { focusAudio, type FocusSoundId } from "./vrFocusAudio";
import { VRDeskToolsPanel } from "./VRDeskToolsPanel";
import { VRDeskPromptLibraryModal } from "./VRDeskPromptLibraryModal";
import { VRDeskBriefingModal } from "./VRDeskBriefingModal";
import { VRCommandPalette, type PaletteAction } from "./VRCommandPalette";
import { VRBulkCommandLauncher } from "./VRBulkCommandLauncher";
import { VRExtraScreenLayer } from "./VRExtraScreenLayer";
import {
  createDefaultMultiScreenState,
  DEFAULT_WORKSPACE_NAMES,
  getVisibleScreensForWorkspace,
  loadMultiScreenState,
  saveMultiScreenState,
  spawnExtraScreen,
  tileScreensOnWorkspace,
  WORKSPACE_IDS,
  type ExtraScreenItem,
  type ExtraScreenKind,
  type MultiScreenState,
  type VirtualWorkspaceId,
} from "./vrMultiScreen";
import {
  computeSnappedMoveRect,
  computeSnappedResizeRect,
  createRafScheduler,
  renderGuidesIntoContainer,
  type ResizeEdge,
  type SpatialRect,
} from "./vrSpatialSnap";
import { VRWidgetLayer } from "./VRWidgetLayer";
import { VRWidgetGalleryModal } from "./VRWidgetGalleryModal";
import { removeStickyPadEntry } from "./vrStickyPad";
import {
  clampMaxFullSlots,
  getWidgetMeta,
  loadCustomWidgetDefs,
  loadDeskWidgets,
  loadMaxFullSlots,
  MAX_CUSTOM_WIDGET_DEFS,
  MAX_WIDGET_INSTANCES,
  minimizeWidget,
  promoteWidgetToFull,
  sanitizeCustomWidgetDefs,
  sanitizeDeskWidgets,
  saveCustomWidgetDefs,
  saveDeskWidgets,
  saveMaxFullSlots,
  spawnDeskWidget,
  type CustomWidgetDefinition,
  type DeskWidgetInstance,
  type DeskWidgetType,
} from "./vrWidgets";
import { VRDeskOSWorkspace } from "./VRDeskOSWorkspace";
import { loadDeskViewMode, saveDeskViewMode, type DeskViewMode } from "./vrTaskChatGrid";

type CustomTabId = "display" | "profile" | "props" | "spatial" | "material" | "env";
type LeftTabId = "inbox" | "bots" | "tasks" | "tickets";
type RightTabId = "session" | "dispatch" | "tools" | "customize";
type FocusWindowId = "none" | "left" | "center" | "right";
type TaskFilterId = "all" | "active" | "queued" | "failed" | "done";
type InboxFilterId = "all" | "urgent" | "gate" | "issue";

const FINISH_OPTIONS: Array<{ id: DeskFinishId; label: string; swatch: string }> = [
  { id: "walnut", label: "Gỗ óc chó", swatch: "#5a3c29" },
  { id: "oak", label: "Gỗ sồi", swatch: "#a98258" },
  { id: "obsidian", label: "Obsidian", swatch: "#1b202b" },
  { id: "carbon", label: "Carbon", swatch: "#2c3444" },
];

const ENV_OPTIONS: Array<{ id: VREnvironmentId; label: string; swatch: string }> = [
  { id: "studio", label: "Studio đêm", swatch: "#0e1a33" },
  { id: "mountain", label: "Bình minh", swatch: "#3d5e87" },
  { id: "obsidian", label: "Không gian tối", swatch: "#04070f" },
];

const LAYOUT_OPTIONS: Array<{ id: VRScreenLayoutId; label: string }> = [
  { id: "triple", label: "3 màn cong" },
  { id: "dual", label: "2 màn song song" },
  { id: "ultrawide", label: "Siêu rộng" },
];

const CAMERA_OPTIONS: Array<{ id: VRCameraPresetId; label: string }> = [
  { id: "vr", label: "Kính VR" },
  { id: "overview", label: "Toàn cảnh" },
  { id: "focus", label: "Cận cảnh" },
  { id: "top", label: "Từ trên" },
];

const ACCENT_SWATCHES = [
  { color: "#38bdf8", label: "Xanh băng" },
  { color: "#f59e0b", label: "Hổ phách" },
  { color: "#10b981", label: "Ngọc lục bảo" },
  { color: "#818cf8", label: "Tím chàm" },
  { color: "#fb7185", label: "Hồng san hô" },
  { color: "#e2e8f0", label: "Bạc sáng" },
];

const DESK_GEAR_TOGGLES: Array<{
  key: "showKeyboard" | "showTrackpad" | "showDeskMat" | "showGlowBar" | "showDust";
  label: string;
}> = [
  { key: "showKeyboard", label: "Bàn phím cơ" },
  { key: "showTrackpad", label: "Bàn di chuột kính" },
  { key: "showDeskMat", label: "Thảm lót bàn" },
  { key: "showGlowBar", label: "Đèn LED gầm bàn" },
  { key: "showDust", label: "Hạt ánh sáng" },
];

const PROP_TOGGLES: Array<{
  key: "showLamp" | "showSpeakers" | "showMug" | "showHeadset" | "showPlant" | "showChair";
  label: string;
}> = [
  { key: "showLamp", label: "Đèn bàn" },
  { key: "showSpeakers", label: "Loa studio" },
  { key: "showMug", label: "Ly cà phê" },
  { key: "showHeadset", label: "Giá kính XR" },
  { key: "showPlant", label: "Cây cảnh" },
  { key: "showChair", label: "Ghế công thái học" },
];

const UI_PANEL_TOGGLES: Array<{
  key:
    | "showLeftPanel"
    | "showCenterPanel"
    | "showRightPanel"
    | "showTopHud"
    | "showBottomDock"
    | "showKpiStrip"
    | "showQuickPrompts"
    | "showClock"
    | "freeLayout"
    | "snapToGrid"
    | "quietMode";
  label: string;
}> = [
  { key: "showLeftPanel", label: "Cửa sổ trái" },
  { key: "showCenterPanel", label: "Cửa sổ chính" },
  { key: "showRightPanel", label: "Cửa sổ phải" },
  { key: "showTopHud", label: "Thanh trên" },
  { key: "showBottomDock", label: "Thanh dưới" },
  { key: "showKpiStrip", label: "Thanh KPI & SLA" },
  { key: "showQuickPrompts", label: "Câu lệnh nhanh" },
  { key: "showClock", label: "Đồng hồ thực" },
  { key: "freeLayout", label: "Bố cục kéo thả" },
  { key: "snapToGrid", label: "Bắt lưới 16px" },
  { key: "quietMode", label: "Chế độ im lặng" },
];

const UI_TAB_TOGGLES: Array<{
  key:
    | "showInboxTab"
    | "showBotsTab"
    | "showTasksTab"
    | "showTicketsTab"
    | "showSecondSessionTab"
    | "showDispatchTab"
    | "showToolsTab"
    | "showCustomTab";
  label: string;
}> = [
  { key: "showInboxTab", label: "Việc & Gates" },
  { key: "showBotsTab", label: "Bot / Agent" },
  { key: "showTasksTab", label: "Task" },
  { key: "showTicketsTab", label: "Ticket" },
  { key: "showSecondSessionTab", label: "Phiên 2" },
  { key: "showDispatchTab", label: "Giao việc" },
  { key: "showToolsTab", label: "Tiện ích" },
  { key: "showCustomTab", label: "Tab Tùy chỉnh" },
];

function statusColorClass(status: string): string {
  switch (status) {
    case "working":
      return "bg-emerald-400";
    case "waiting":
      return "bg-amber-400";
    case "blocked":
      return "bg-rose-400";
    case "done":
      return "bg-sky-400";
    default:
      return "bg-slate-400";
  }
}

function statusViLabel(status: string): string {
  switch (status) {
    case "working":
      return "Đang chạy";
    case "waiting":
      return "Chờ";
    case "blocked":
      return "Bị chặn";
    case "done":
      return "Xong";
    case "failed":
      return "Lỗi";
    case "queued":
      return "Chờ";
    default:
      return "Sẵn sàng";
  }
}

function glassBg(opacity: number): string {
  return `rgba(10, 15, 28, ${opacity.toFixed(2)})`;
}

function severityMeta(sev: AlertSeverity): { label: string; border: string; bg: string; badge: string } {
  if (sev === "urgent") {
    return {
      label: "Khẩn",
      border: "border-rose-400/32",
      bg: "bg-rose-500/[0.08]",
      badge: "border-rose-400/40 bg-rose-500/20 text-rose-100",
    };
  }
  if (sev === "high") {
    return {
      label: "Cao",
      border: "border-amber-400/28",
      bg: "bg-amber-500/[0.07]",
      badge: "border-amber-400/40 bg-amber-500/20 text-amber-100",
    };
  }
  return {
    label: "Thường",
    border: "border-slate-300/14",
    bg: "bg-white/[0.035]",
    badge: "border-slate-300/20 bg-white/[0.08] text-slate-200",
  };
}

function formatClock(d: Date): string {
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export interface VRDeskViewportProps {
  me: Me;
  orgId?: string;
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  companyTasks: BotTask[];
  tickets: TicketBoardRow[];
  pinnedBotIds: string[];
  sentGateIds: Set<string>;
  gateDeliveries: Record<string, GateDeliveryState>;
  sessionToBotId: Map<string, string>;
  deskState: DeskState;
  busyTaskId?: string | null;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  onTogglePinBot?: (botId: string) => void;
  onResolveGate: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
  onJumpBot: (botId: string, openInNew?: boolean) => void;
  onJump3D: (botId: string) => void;
  onJumpMap: (botId: string) => void;
  onOpenSelfHeal: () => void;
  onOpenDeskSettings?: () => void;
  onSwitchTo2D: () => void;
}

export function VRDeskViewport({
  me,
  orgId,
  bots,
  gates,
  findings,
  companyTasks,
  tickets,
  pinnedBotIds,
  sentGateIds,
  gateDeliveries,
  sessionToBotId,
  deskState,
  busyTaskId,
  onChangeDeskState,
  onTogglePinBot,
  onResolveGate,
  onTaskAction,
  onDispatchTask,
  onOpenTicket,
  onJumpBot,
  onJump3D,
  onJumpMap,
  onOpenSelfHeal,
  onOpenDeskSettings,
  onSwitchTo2D,
}: VRDeskViewportProps) {
  const mountRef = useRef<HTMLDivElement>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const controllerRef = useRef<VRDeskController | null>(null);
  const cockpitRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const importInputRef = useRef<HTMLInputElement>(null);
  const prevGateCountRef = useRef(gates.length);
  const mainGuideLayerRef = useRef<HTMLDivElement>(null);
  const mainHudRef = useRef<HTMLDivElement>(null);
  const mainWinRefs = useRef<Record<DeskWindowSlotId, HTMLElement | null>>({
    left: null,
    center: null,
    right: null,
  });
  const dragStateRef = useRef<{
    slot: DeskWindowSlotId;
    mode: "drag" | "resize";
    edge: ResizeEdge;
    startX: number;
    startY: number;
    origin: SpatialRect;
    others: SpatialRect[];
    lastRect: SpatialRect;
    stageW: number;
    stageH: number;
    el: HTMLElement | null;
  } | null>(null);

  const [vrConfig, setVrConfig] = useState<VRDeskCustomConfig>(() => loadVRDeskConfig(me.email));
  const [userPrefs, setUserPrefs] = useState<DeskUserPreferences>(() => loadUserPreferences(me.email));
  const [presets, setPresets] = useState<VRDeskWorkspacePreset[]>(() => loadWorkspacePresets(me.email));
  const [presetDraftName, setPresetDraftName] = useState("");
  const [windowLayout, setWindowLayout] = useState<DeskWindowLayout>(
    () => loadWindowLayout(me.email) ?? createDefaultWindowLayout(),
  );
  const [draggingActive, setDraggingActive] = useState(false);
  const [syncStatus, setSyncStatus] = useState<"idle" | "syncing" | "synced" | "local">("idle");
  const [isCompactScreen, setIsCompactScreen] = useState(false);
  const [multiScreen, setMultiScreen] = useState<MultiScreenState>(() => loadMultiScreenState(me.email));
  const [widgets, setWidgets] = useState<DeskWidgetInstance[]>(() => loadDeskWidgets(me.email));
  const [customWidgetDefs, setCustomWidgetDefs] = useState<CustomWidgetDefinition[]>(() => loadCustomWidgetDefs(me.email));
  const [maxFullWidgetSlots, setMaxFullWidgetSlots] = useState<number>(() => loadMaxFullSlots(me.email));
  const [widgetGalleryOpen, setWidgetGalleryOpen] = useState(false);
  const [spawnMenuOpen, setSpawnMenuOpen] = useState(false);
  const remoteHydratedRef = useRef(false);
  const skipNextSyncPushRef = useRef(true);

  // Work mode vs 3D Desk Inspect mode
  const [workMode, setWorkMode] = useState(true);
  const [cameraPreset, setCameraPreset] = useState<VRCameraPresetId>("vr");
  const [dockCollapsed, setDockCollapsed] = useState(false);
  const [customPopoverOpen, setCustomPopoverOpen] = useState(false);
  const [customTab, setCustomTab] = useState<CustomTabId>("display");
  const [hoverLabel, setHoverLabel] = useState<string | null>(null);
  const [contextLost, setContextLost] = useState(false);

  // Per-window states
  const [leftOpen, setLeftOpen] = useState(() => vrConfig.showLeftPanel);
  const [centerOpen, setCenterOpen] = useState(() => vrConfig.showCenterPanel);
  const [rightOpen, setRightOpen] = useState(() => vrConfig.showRightPanel);
  const [focusWin, setFocusWin] = useState<FocusWindowId>("none");
  const [leftTab, setLeftTab] = useState<LeftTabId>(() => vrConfig.defaultLeftTab);
  const [rightTab, setRightTab] = useState<RightTabId>(() =>
    vrConfig.defaultRightTab === "session" && bots.length > 1 ? "session" : vrConfig.defaultRightTab,
  );
  const [leftFilter, setLeftFilter] = useState("");
  const [inboxFilter, setInboxFilter] = useState<InboxFilterId>("all");
  const [taskFilter, setTaskFilter] = useState<TaskFilterId>("all");

  // Active bots in Center / Right windows
  const [centerBotOverride, setCenterBotOverride] = useState<string | null>(null);
  const [rightBotOverride, setRightBotOverride] = useState<string | null>(null);
  const [centerPrefill, setCenterPrefill] = useState<{ text: string; version: number }>({ text: "", version: 0 });
  const [refreshTick, setRefreshTick] = useState(0);

  // Spotlight, Broadcast, Prompt Library, Briefing, Toast, Break Reminder
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [bulkLauncherOpen, setBulkLauncherOpen] = useState(false);
  const [promptLibraryOpen, setPromptLibraryOpen] = useState(false);
  const [briefingOpen, setBriefingOpen] = useState(false);
  const [broadcastOpen, setBroadcastOpen] = useState(false);
  const [broadcastText, setBroadcastText] = useState("");
  const [broadcastTargets, setBroadcastTargets] = useState<string[]>([]);
  const [broadcastBusy, setBroadcastBusy] = useState(false);
  const [broadcastConfirm, setBroadcastConfirm] = useState(false);
  const [toast, setToast] = useState<{ id: number; text: string; actionLabel?: string; onAction?: () => void } | null>(
    null,
  );
  const [breakAlertDue, setBreakAlertDue] = useState(false);
  const [workMinutesElapsed, setWorkMinutesElapsed] = useState(0);

  // All-day employee tools (Clock, Pomodoro, Checklist, Sticky Notes, Quick Prompts)
  const [clockText, setClockText] = useState(() => formatClock(new Date()));
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [timerDurationMin, setTimerDurationMin] = useState(25);
  const [timerSeconds, setTimerSeconds] = useState(25 * 60);
  const [timerRunning, setTimerRunning] = useState(false);
  const [todos, setTodos] = useState<DeskTodoItem[]>(() => loadDeskTodos(me.email));
  const [notes, setNotes] = useState<string>(() => loadDeskNotes(me.email));
  const [quickPrompts, setQuickPrompts] = useState<DeskQuickPrompt[]>(() => loadQuickPrompts(me.email));
  const [deskViewMode, setDeskViewMode] = useState<DeskViewMode>(() => loadDeskViewMode(me.email));
  const switchDeskViewMode = useCallback(
    (mode: DeskViewMode) => {
      setDeskViewMode(mode);
      saveDeskViewMode(me.email, mode);
    },
    [me.email],
  );

  // Inline gate resolution & quick dispatch
  const [resolvingGateId, setResolvingGateId] = useState<string | null>(null);
  const [dispatchTitle, setDispatchTitle] = useState("");
  const [dispatchSpec, setDispatchSpec] = useState("");
  const [dispatchBotId, setDispatchBotId] = useState("");
  const [dispatchBusy, setDispatchBusy] = useState(false);
  const [dispatchNote, setDispatchNote] = useState<string | null>(null);

  const botMap = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);
  const pinnedSet = useMemo(() => new Set(pinnedBotIds), [pinnedBotIds]);

  const showToast = useCallback((text: string, actionLabel?: string, onAction?: () => void) => {
    setToast({ id: Date.now(), text, actionLabel, onAction });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const id = window.setTimeout(() => setToast(null), 5000);
    return () => window.clearTimeout(id);
  }, [toast]);

  // Live clock & SLA tick (every 30s) + optional auto-environment by time of day
  useEffect(() => {
    const syncClock = () => {
      const now = new Date();
      setClockText(formatClock(now));
      setNowMs(now.getTime());
      if (vrConfig.autoEnvByTime) {
        const autoEnv = getAutoEnvironmentByHour(now.getHours());
        controllerRef.current?.setEnvironment(autoEnv);
      }
    };
    syncClock();
    const id = window.setInterval(syncClock, 30000);
    return () => window.clearInterval(id);
  }, [vrConfig.autoEnvByTime]);

  // Gentle break reminder tracker (increments every 60s)
  useEffect(() => {
    const id = window.setInterval(() => {
      setWorkMinutesElapsed((prev) => {
        const next = prev + 1;
        if (next >= userPrefs.breakIntervalMin) {
          setBreakAlertDue(true);
          if (!vrConfig.quietMode && userPrefs.chimeEnabled) {
            focusAudio.playChime(userPrefs.focusVolume || 0.3);
          }
          return 0;
        }
        return next;
      });
    }, 60000);
    return () => window.clearInterval(id);
  }, [userPrefs.breakIntervalMin, userPrefs.chimeEnabled, userPrefs.focusVolume, vrConfig.quietMode]);

  // Ambient focus soundscape cleanup on unmount
  useEffect(() => {
    return () => {
      focusAudio.stop();
    };
  }, []);

  // Pomodoro countdown tick
  useEffect(() => {
    if (!timerRunning) return undefined;
    const id = window.setInterval(() => {
      setTimerSeconds((prev) => {
        if (prev <= 1) {
          setTimerRunning(false);
          if (!vrConfig.quietMode && userPrefs.chimeEnabled) {
            focusAudio.playChime(userPrefs.focusVolume || 0.3);
          }
          showToast("Hết giờ tập trung! Nghỉ ngơi ngắn vài phút nhé.");
          return timerDurationMin * 60;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [showToast, timerDurationMin, timerRunning, userPrefs.chimeEnabled, userPrefs.focusVolume, vrConfig.quietMode]);

  // New incoming gate spatial toast notification (respects Quiet Focus Mode!)
  useEffect(() => {
    if (gates.length > prevGateCountRef.current && !vrConfig.quietMode) {
      const newest = gates[0];
      if (userPrefs.chimeEnabled) focusAudio.playChime(userPrefs.focusVolume || 0.25);
      showToast(
        `Gate mới chờ duyệt: ${newest?.question ?? "Cần xác nhận"}`,
        "Xem ngay",
        () => {
          setWorkMode(true);
          setLeftOpen(true);
          setLeftTab("inbox");
        },
      );
    }
    prevGateCountRef.current = gates.length;
  }, [gates, showToast, userPrefs.chimeEnabled, userPrefs.focusVolume, vrConfig.quietMode]);

  const workingCount = useMemo(() => bots.filter((b) => b.status === "working").length, [bots]);
  const failedTasks = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed"),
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
  const completionRate = useMemo(() => {
    const denom = doneTasksCount + failedTasks.length + activeTasksCount;
    if (denom === 0) return null;
    return Math.round((doneTasksCount / denom) * 100);
  }, [activeTasksCount, doneTasksCount, failedTasks.length]);
  const blockedBots = useMemo(() => bots.filter((b) => b.status === "blocked"), [bots]);
  const escalatedTicketsCount = useMemo(
    () => tickets.filter((t) => t.escalated || t.boardStatus === "escalated").length,
    [tickets],
  );
  const issueCount = failedTasks.length + blockedBots.length + findings.length;

  const priorityQueue = useMemo(
    () =>
      buildPriorityQueue({
        gates,
        failedTasks,
        blockedBots,
        findings,
        tickets,
        nowMs,
        warnMin: userPrefs.gateWarnMin,
        slaMin: userPrefs.gateSlaMin,
      }),
    [blockedBots, failedTasks, findings, gates, nowMs, tickets, userPrefs.gateSlaMin, userPrefs.gateWarnMin],
  );

  const urgentCount = useMemo(
    () => priorityQueue.filter((item) => item.severity === "urgent").length,
    [priorityQueue],
  );
  const filteredPriorityQueue = useMemo(() => {
    if (inboxFilter === "all") return priorityQueue;
    if (inboxFilter === "urgent") return priorityQueue.filter((x) => x.severity === "urgent");
    if (inboxFilter === "gate") return priorityQueue.filter((x) => x.kind === "gate");
    return priorityQueue.filter((x) => x.kind !== "gate");
  }, [inboxFilter, priorityQueue]);

  const oldestGateSla = useMemo(() => {
    let minRem: number | null = null;
    let maxAge = -1;
    for (const item of priorityQueue) {
      if (item.kind !== "gate" || item.ageMin === null) continue;
      if (item.ageMin > maxAge) {
        maxAge = item.ageMin;
        minRem = item.slaRemainingMin;
      }
    }
    return maxAge >= 0 ? { ageMin: maxAge, remainingMin: minRem } : null;
  }, [priorityQueue]);

  const inboxBadge = priorityQueue.length;

  // Status-aware 3D desk LED color reflecting real fleet health
  useEffect(() => {
    const hex = urgentCount > 0 || issueCount > 0 ? "#fb7185" : gates.length > 0 ? "#f59e0b" : null;
    controllerRef.current?.setHealthAccentOverride(hex);
  }, [gates.length, issueCount, urgentCount]);

  const activePanel =
    deskState.panels.find((p) => p.panelId === deskState.activePanelId) ?? deskState.panels[0] ?? null;

  const centerBot = useMemo(() => {
    if (centerBotOverride && botMap.has(centerBotOverride)) return botMap.get(centerBotOverride)!;
    if (activePanel && botMap.has(activePanel.botId)) return botMap.get(activePanel.botId)!;
    return bots[0] ?? null;
  }, [activePanel, botMap, bots, centerBotOverride]);

  const centerPanelItem = useMemo(() => {
    if (!centerBot) return null;
    return deskState.panels.find((p) => p.botId === centerBot.id) ?? null;
  }, [centerBot, deskState.panels]);

  const rightBot = useMemo(() => {
    if (rightBotOverride && botMap.has(rightBotOverride)) return botMap.get(rightBotOverride)!;
    const secondPanel = deskState.panels.find((p) => p.botId !== centerBot?.id);
    if (secondPanel && botMap.has(secondPanel.botId)) return botMap.get(secondPanel.botId)!;
    const otherBot = bots.find((b) => b.id !== centerBot?.id);
    return otherBot ?? centerBot ?? null;
  }, [botMap, bots, centerBot, deskState.panels, rightBotOverride]);

  const rightPanelItem = useMemo(() => {
    if (!rightBot) return null;
    return deskState.panels.find((p) => p.botId === rightBot.id) ?? null;
  }, [deskState.panels, rightBot]);

  const effectiveDispatchBotId = useMemo(() => {
    if (dispatchBotId && botMap.has(dispatchBotId)) return dispatchBotId;
    return centerBot?.id ?? bots[0]?.id ?? "";
  }, [botMap, bots, centerBot?.id, dispatchBotId]);

  const qLeft = leftFilter.trim().toLowerCase();
  const filteredBots = useMemo(() => {
    const sorted = [...bots].sort((a, b) => Number(pinnedSet.has(b.id)) - Number(pinnedSet.has(a.id)));
    if (!qLeft) return sorted;
    return sorted.filter((b) => `${b.name} ${b.id} ${b.repo} ${b.kind} ${b.status}`.toLowerCase().includes(qLeft));
  }, [bots, pinnedSet, qLeft]);

  const filteredTasks = useMemo(() => {
    return companyTasks.filter((tk) => {
      const bucket = normalizeDeskTaskBucket(tk.status);
      if (taskFilter !== "all" && bucket !== taskFilter) return false;
      if (qLeft && !`${tk.title} ${tk.taskId} ${tk.botName ?? ""} ${tk.status}`.toLowerCase().includes(qLeft)) {
        return false;
      }
      return true;
    });
  }, [companyTasks, qLeft, taskFilter]);

  const filteredTickets = useMemo(() => {
    if (!qLeft) return tickets;
    return tickets.filter((row) =>
      `${row.title} ${row.id} ${row.botName ?? ""} ${row.status} ${row.route ?? ""}`.toLowerCase().includes(qLeft),
    );
  }, [qLeft, tickets]);

  const updateConfig = useCallback(
    (patch: Partial<VRDeskCustomConfig>) => {
      if (patch.showLeftPanel === true) setLeftOpen(true);
      if (patch.showLeftPanel === false) {
        setLeftOpen(false);
        setFocusWin((f) => (f === "left" ? "none" : f));
      }
      if (patch.showCenterPanel === true) setCenterOpen(true);
      if (patch.showCenterPanel === false) {
        setCenterOpen(false);
        setFocusWin((f) => (f === "center" ? "none" : f));
      }
      if (patch.showRightPanel === true) setRightOpen(true);
      if (patch.showRightPanel === false) {
        setRightOpen(false);
        setFocusWin((f) => (f === "right" ? "none" : f));
      }
      if (patch.defaultLeftTab) setLeftTab(patch.defaultLeftTab);
      if (patch.defaultRightTab) setRightTab(patch.defaultRightTab);
      setVrConfig((prev) => {
        const next = { ...prev, ...patch };
        saveVRDeskConfig(me.email, next);
        return next;
      });
    },
    [me.email],
  );

  const applyDisplayPreset = useCallback(
    (preset: "full" | "focus" | "monitor") => {
      if (preset === "full") {
        updateConfig({
          showLeftPanel: true,
          showCenterPanel: true,
          showRightPanel: true,
          showTopHud: true,
          showBottomDock: true,
          showQuickPrompts: true,
          showClock: true,
          showInboxTab: true,
          showBotsTab: true,
          showTasksTab: true,
          showTicketsTab: true,
          showSecondSessionTab: true,
          showDispatchTab: true,
          showToolsTab: true,
          showCustomTab: true,
          showKeyboard: true,
          showTrackpad: true,
          showDeskMat: true,
          showLamp: true,
          showSpeakers: true,
          showMug: true,
          showHeadset: true,
          showPlant: true,
          showChair: true,
        });
      } else if (preset === "focus") {
        updateConfig({
          showLeftPanel: false,
          showCenterPanel: true,
          showRightPanel: false,
          showTopHud: true,
          showBottomDock: true,
          showQuickPrompts: true,
          showKeyboard: true,
          showTrackpad: true,
          showDeskMat: true,
          showLamp: true,
          showSpeakers: false,
          showMug: false,
          showHeadset: false,
          showPlant: false,
          showChair: false,
        });
      } else {
        updateConfig({
          showLeftPanel: true,
          showCenterPanel: true,
          showRightPanel: true,
          showTopHud: true,
          showBottomDock: true,
          showInboxTab: true,
          showBotsTab: true,
          showTasksTab: true,
          showTicketsTab: true,
          showSecondSessionTab: true,
          showDispatchTab: false,
          showToolsTab: true,
          showCustomTab: false,
          defaultLeftTab: "inbox",
          defaultRightTab: "session",
        });
      }
      setFocusWin("none");
    },
    [updateConfig],
  );

  const handleSaveCustomPreset = () => {
    const clean = presetDraftName.trim();
    if (!clean) return;
    const item: VRDeskWorkspacePreset = {
      id: `p_${Date.now()}`,
      name: clean,
      config: { ...vrConfig },
    };
    const next = [item, ...presets].slice(0, 8);
    setPresets(next);
    saveWorkspacePresets(me.email, next);
    setPresetDraftName("");
    showToast(`Đã lưu bố cục “${clean}”.`);
  };

  const handleApplySavedPreset = (preset: VRDeskWorkspacePreset) => {
    const merged = { ...DEFAULT_VR_DESK_CONFIG, ...preset.config };
    setVrConfig(merged);
    saveVRDeskConfig(me.email, merged);
    setLeftOpen(merged.showLeftPanel);
    setCenterOpen(merged.showCenterPanel);
    setRightOpen(merged.showRightPanel);
    setLeftTab(merged.defaultLeftTab);
    setRightTab(merged.defaultRightTab);
    setFocusWin("none");
    showToast(`Đã áp dụng bố cục “${preset.name}”.`);
  };

  const handleDeleteSavedPreset = (id: string) => {
    const next = presets.filter((p) => p.id !== id);
    setPresets(next);
    saveWorkspacePresets(me.email, next);
  };

  const updateUserPrefs = useCallback(
    (patch: Partial<DeskUserPreferences>) => {
      setUserPrefs((prev) => {
        const next = { ...prev, ...patch };
        saveUserPreferences(me.email, next);
        return next;
      });
    },
    [me.email],
  );

  const handleChangeFocusSound = useCallback(
    (sound: FocusSoundId) => {
      updateUserPrefs({ focusSound: sound });
      focusAudio.start(sound, userPrefs.focusVolume);
    },
    [updateUserPrefs, userPrefs.focusVolume],
  );

  const handleChangeFocusVolume = useCallback(
    (vol: number) => {
      updateUserPrefs({ focusVolume: vol });
      focusAudio.setVolume(vol);
    },
    [updateUserPrefs],
  );

  const handleSaveQuickPrompts = useCallback(
    (next: DeskQuickPrompt[]) => {
      setQuickPrompts(next);
      saveQuickPrompts(me.email, next);
    },
    [me.email],
  );

  const handleResetWindowLayout = useCallback(() => {
    const rect = stageRef.current?.getBoundingClientRect();
    const fresh = createDefaultWindowLayout(rect?.width ?? 1360, rect?.height ?? 680);
    setWindowLayout(fresh);
    saveWindowLayout(me.email, fresh);
    showToast("Đã sắp xếp lại vị trí 3 cửa sổ.");
  }, [me.email, showToast]);

  const bringWindowToFront = useCallback(
    (slot: DeskWindowSlotId) => {
      setWindowLayout((prev) => {
        const maxZ = Math.max(prev.left.z, prev.center.z, prev.right.z);
        if (prev[slot].z === maxZ && maxZ > 0) return prev;
        const next = { ...prev, [slot]: { ...prev[slot], z: maxZ + 1 } };
        saveWindowLayout(me.email, next);
        return next;
      });
    },
    [me.email],
  );

  const startWindowDragOrResize = useCallback(
    (slot: DeskWindowSlotId, mode: "drag" | "resize", e: React.PointerEvent, edge: ResizeEdge = "se") => {
      if (!vrConfig.freeLayout || focusWin !== "none") return;
      e.preventDefault();
      e.stopPropagation();
      try {
        (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
      } catch {
        /* ignore synthetic pointer events */
      }
      bringWindowToFront(slot);
      const r = windowLayout[slot];
      const stageRect = stageRef.current?.getBoundingClientRect();
      const stageW = stageRect?.width ?? 1400;
      const stageH = stageRect?.height ?? 720;
      const origin: SpatialRect = { x: r.x, y: r.y, width: r.width, height: r.height };

      const others: SpatialRect[] = [];
      if (slot !== "left" && leftOpen) others.push(windowLayout.left);
      if (slot !== "center" && centerOpen) others.push(windowLayout.center);
      if (slot !== "right" && rightOpen) others.push(windowLayout.right);
      for (const s of getVisibleScreensForWorkspace(multiScreen, multiScreen.activeWorkspace)) {
        if (!s.minimized && !s.maximized) {
          others.push({ x: s.x, y: s.y, width: s.width, height: s.height });
        }
      }

      const el = mainWinRefs.current[slot];
      if (el) el.classList.add("is-interacting");
      stageRef.current?.classList.add("vr-spatial-stage-interacting");

      dragStateRef.current = {
        slot,
        mode,
        edge,
        startX: e.clientX,
        startY: e.clientY,
        origin,
        others,
        lastRect: origin,
        stageW,
        stageH,
        el,
      };
      setDraggingActive(true);
    },
    [bringWindowToFront, centerOpen, focusWin, leftOpen, multiScreen, rightOpen, vrConfig.freeLayout, windowLayout],
  );

  // Keep free-floating windows inside stage bounds & detect compact screens
  useEffect(() => {
    const el = stageRef.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (!rect || rect.width <= 0 || rect.height <= 0) return;
      setIsCompactScreen(rect.width < 980);
      setWindowLayout((prev) => {
        const clamped = clampWindowLayout(prev, rect.width, rect.height);
        const unchanged =
          clamped.left.x === prev.left.x &&
          clamped.left.y === prev.left.y &&
          clamped.left.width === prev.left.width &&
          clamped.left.height === prev.left.height &&
          clamped.center.x === prev.center.x &&
          clamped.center.y === prev.center.y &&
          clamped.center.width === prev.center.width &&
          clamped.center.height === prev.center.height &&
          clamped.right.x === prev.right.x &&
          clamped.right.y === prev.right.y &&
          clamped.right.width === prev.right.width &&
          clamped.right.height === prev.right.height;
        return unchanged ? prev : clamped;
      });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [workMode]);

  // Initial cross-device profile hydration from server
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const res = await fetchRemoteDeskProfile();
      if (cancelled) return;
      remoteHydratedRef.current = true;
      if (!res.ok) {
        setSyncStatus("local");
        return;
      }
      const remote = res.profile;
      const localTs = Date.parse(loadLocalProfileUpdatedAt(me.email) ?? "") || 0;
      const remoteTs = remote?.updatedAt ? Date.parse(remote.updatedAt) || 0 : 0;
      if (remote && remote.version === 1 && remoteTs > localTs) {
        skipNextSyncPushRef.current = true;
        if (remote.vrConfig) {
          const merged = { ...DEFAULT_VR_DESK_CONFIG, ...remote.vrConfig };
          setVrConfig(merged);
          saveVRDeskConfig(me.email, merged);
          setLeftOpen(merged.showLeftPanel);
          setCenterOpen(merged.showCenterPanel);
          setRightOpen(merged.showRightPanel);
        }
        if (remote.userPrefs) {
          const mergedPrefs = { ...DEFAULT_USER_PREFS, ...remote.userPrefs };
          setUserPrefs(mergedPrefs);
          saveUserPreferences(me.email, mergedPrefs);
        }
        if (Array.isArray(remote.quickPrompts) && remote.quickPrompts.length > 0) {
          setQuickPrompts(remote.quickPrompts);
          saveQuickPrompts(me.email, remote.quickPrompts);
        }
        if (Array.isArray(remote.presets)) {
          setPresets(remote.presets);
          saveWorkspacePresets(me.email, remote.presets);
        }
        if (remote.windowLayout) {
          setWindowLayout(remote.windowLayout);
          saveWindowLayout(me.email, remote.windowLayout);
        }
        if (remote.multiScreen && typeof remote.multiScreen === "object") {
          const ms = remote.multiScreen as Partial<MultiScreenState>;
          const activeWorkspace: VirtualWorkspaceId =
            ms.activeWorkspace === "ws2" || ms.activeWorkspace === "ws3" ? ms.activeWorkspace : "ws1";
          const workspaceNames: Record<VirtualWorkspaceId, string> = {
            ws1:
              typeof ms.workspaceNames?.ws1 === "string" && ms.workspaceNames.ws1.trim()
                ? ms.workspaceNames.ws1.trim().slice(0, 24)
                : DEFAULT_WORKSPACE_NAMES.ws1,
            ws2:
              typeof ms.workspaceNames?.ws2 === "string" && ms.workspaceNames.ws2.trim()
                ? ms.workspaceNames.ws2.trim().slice(0, 24)
                : DEFAULT_WORKSPACE_NAMES.ws2,
            ws3:
              typeof ms.workspaceNames?.ws3 === "string" && ms.workspaceNames.ws3.trim()
                ? ms.workspaceNames.ws3.trim().slice(0, 24)
                : DEFAULT_WORKSPACE_NAMES.ws3,
          };
          const screens = Array.isArray(ms.screens)
            ? ms.screens.filter(
                (s): s is ExtraScreenItem =>
                  Boolean(
                    s &&
                      typeof s.id === "string" &&
                      typeof s.title === "string" &&
                      typeof s.x === "number" &&
                      typeof s.y === "number" &&
                      typeof s.width === "number" &&
                      typeof s.height === "number" &&
                      typeof s.z === "number",
                  ),
              )
            : [];
          const nextMs: MultiScreenState = { activeWorkspace, workspaceNames, screens };
          setMultiScreen(nextMs);
          saveMultiScreenState(me.email, nextMs);
        }
        if (Array.isArray(remote.widgets)) {
          const nextW = sanitizeDeskWidgets(remote.widgets);
          setWidgets(nextW);
          saveDeskWidgets(me.email, nextW);
        }
        if (Array.isArray(remote.customWidgets)) {
          const nextDefs = sanitizeCustomWidgetDefs(remote.customWidgets);
          setCustomWidgetDefs(nextDefs);
          saveCustomWidgetDefs(me.email, nextDefs);
        }
        if (Array.isArray(remote.todos)) {
          setTodos(remote.todos);
          saveDeskTodos(me.email, remote.todos);
        }
        if (typeof remote.notes === "string") {
          setNotes(remote.notes);
          saveDeskNotes(me.email, remote.notes);
        }
        if (remote.updatedAt) saveLocalProfileUpdatedAt(me.email, remote.updatedAt);
      }
      setSyncStatus("synced");
    })();
    return () => {
      cancelled = true;
    };
  }, [me.email]);

  useEffect(() => {
    if (!draggingActive) return undefined;
    const scheduler = createRafScheduler();

    const applyPreview = (dx: number, dy: number, altKey: boolean) => {
      const ds = dragStateRef.current;
      if (!ds) return;
      const result =
        ds.mode === "drag"
          ? computeSnappedMoveRect(
              {
                x: ds.origin.x + dx,
                y: ds.origin.y + dy,
                width: ds.origin.width,
                height: ds.origin.height,
              },
              ds.stageW,
              ds.stageH,
              ds.others,
              { snapEnabled: vrConfig.snapToGrid, bypassSnap: altKey, minVisibleTop: 96 },
            )
          : computeSnappedResizeRect(
              ds.origin,
              dx,
              dy,
              ds.edge,
              ds.stageW,
              ds.stageH,
              ds.others,
              { snapEnabled: vrConfig.snapToGrid, bypassSnap: altKey, minWidth: 250, minHeight: 220 },
            );

      ds.lastRect = result.rect;
      if (ds.el) {
        ds.el.style.left = `${result.rect.x}px`;
        ds.el.style.top = `${result.rect.y}px`;
        ds.el.style.width = `${result.rect.width}px`;
        ds.el.style.height = `${result.rect.height}px`;
      }
      renderGuidesIntoContainer(mainGuideLayerRef.current, result.guides);

      const hud = mainHudRef.current;
      if (hud) {
        const primary =
          ds.mode === "resize"
            ? `${result.rect.width} × ${result.rect.height}`
            : `${result.rect.x}, ${result.rect.y}`;
        hud.textContent = result.modeLabel ? `${primary} · ${result.modeLabel}` : primary;
        hud.style.left = `${Math.max(8, Math.min(ds.stageW - 180, result.rect.x + result.rect.width / 2 - 70))}px`;
        hud.style.top = `${Math.max(8, result.rect.y - 26)}px`;
        hud.style.opacity = "1";
      }
    };

    const onMove = (e: PointerEvent) => {
      const ds = dragStateRef.current;
      if (!ds) return;
      const dx = e.clientX - ds.startX;
      const dy = e.clientY - ds.startY;
      const alt = e.altKey;
      scheduler.schedule(() => applyPreview(dx, dy, alt));
    };

    const onUp = () => {
      scheduler.flush();
      const ds = dragStateRef.current;
      if (ds) {
        ds.el?.classList.remove("is-interacting");
        const finalRect = ds.lastRect;
        const slot = ds.slot;
        setWindowLayout((latest) => {
          const next = { ...latest, [slot]: { ...latest[slot], ...finalRect } };
          saveWindowLayout(me.email, next);
          return next;
        });
      }
      renderGuidesIntoContainer(mainGuideLayerRef.current, []);
      if (mainHudRef.current) mainHudRef.current.style.opacity = "0";
      stageRef.current?.classList.remove("vr-spatial-stage-interacting");
      dragStateRef.current = null;
      setDraggingActive(false);
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      scheduler.cancel();
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  }, [draggingActive, me.email, vrConfig.snapToGrid]);

  const handleExportProfile = () => {
    const bundle: DeskUserProfileBundle = {
      version: 1,
      exportedAt: new Date().toISOString(),
      userKey: me.email,
      vrConfig,
      userPrefs,
      quickPrompts,
      presets,
      windowLayout,
      multiScreen,
      widgets,
      customWidgets: customWidgetDefs,
      todos,
      notes,
    };
    const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `vr-desk-profile-${(me.email || "user").replace(/[^a-z0-9]/gi, "_")}.json`;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("Đã xuất hồ sơ cá nhân hóa (.json).");
  };

  const handleImportProfileFile = async (file: File | null) => {
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Partial<DeskUserProfileBundle>;
      if (!parsed || parsed.version !== 1) {
        showToast("Tệp hồ sơ không đúng định dạng.");
        return;
      }
      if (parsed.vrConfig) {
        const merged = { ...DEFAULT_VR_DESK_CONFIG, ...parsed.vrConfig };
        setVrConfig(merged);
        saveVRDeskConfig(me.email, merged);
        setLeftOpen(merged.showLeftPanel);
        setCenterOpen(merged.showCenterPanel);
        setRightOpen(merged.showRightPanel);
      }
      if (parsed.userPrefs) {
        const mergedPrefs = { ...DEFAULT_USER_PREFS, ...parsed.userPrefs };
        setUserPrefs(mergedPrefs);
        saveUserPreferences(me.email, mergedPrefs);
      }
      if (Array.isArray(parsed.quickPrompts) && parsed.quickPrompts.length > 0) {
        setQuickPrompts(parsed.quickPrompts);
        saveQuickPrompts(me.email, parsed.quickPrompts);
      }
      if (Array.isArray(parsed.presets)) {
        setPresets(parsed.presets);
        saveWorkspacePresets(me.email, parsed.presets);
      }
      if (parsed.windowLayout) {
        setWindowLayout(parsed.windowLayout);
        saveWindowLayout(me.email, parsed.windowLayout);
      }
      if (parsed.multiScreen && typeof parsed.multiScreen === "object") {
        const ms = parsed.multiScreen as Partial<MultiScreenState>;
        const activeWorkspace: VirtualWorkspaceId =
          ms.activeWorkspace === "ws2" || ms.activeWorkspace === "ws3" ? ms.activeWorkspace : "ws1";
        const workspaceNames: Record<VirtualWorkspaceId, string> = {
          ws1:
            typeof ms.workspaceNames?.ws1 === "string" && ms.workspaceNames.ws1.trim()
              ? ms.workspaceNames.ws1.trim().slice(0, 24)
              : DEFAULT_WORKSPACE_NAMES.ws1,
          ws2:
            typeof ms.workspaceNames?.ws2 === "string" && ms.workspaceNames.ws2.trim()
              ? ms.workspaceNames.ws2.trim().slice(0, 24)
              : DEFAULT_WORKSPACE_NAMES.ws2,
          ws3:
            typeof ms.workspaceNames?.ws3 === "string" && ms.workspaceNames.ws3.trim()
              ? ms.workspaceNames.ws3.trim().slice(0, 24)
              : DEFAULT_WORKSPACE_NAMES.ws3,
        };
        const screens = Array.isArray(ms.screens)
          ? ms.screens.filter(
              (s): s is ExtraScreenItem =>
                Boolean(
                  s &&
                    typeof s.id === "string" &&
                    typeof s.title === "string" &&
                    typeof s.x === "number" &&
                    typeof s.y === "number" &&
                    typeof s.width === "number" &&
                    typeof s.height === "number" &&
                    typeof s.z === "number",
                ),
            )
          : [];
        const nextMs: MultiScreenState = { activeWorkspace, workspaceNames, screens };
        setMultiScreen(nextMs);
        saveMultiScreenState(me.email, nextMs);
      }
      if (Array.isArray(parsed.widgets)) {
        const nextW = sanitizeDeskWidgets(parsed.widgets);
        setWidgets(nextW);
        saveDeskWidgets(me.email, nextW);
      }
      if (Array.isArray(parsed.customWidgets)) {
        const nextDefs = sanitizeCustomWidgetDefs(parsed.customWidgets);
        setCustomWidgetDefs(nextDefs);
        saveCustomWidgetDefs(me.email, nextDefs);
      }
      if (Array.isArray(parsed.todos)) {
        setTodos(parsed.todos);
        saveDeskTodos(me.email, parsed.todos);
      }
      if (typeof parsed.notes === "string") {
        setNotes(parsed.notes);
        saveDeskNotes(me.email, parsed.notes);
      }
      showToast("Đã nhập cấu hình cá nhân thành công!");
    } catch {
      showToast("Không thể đọc tệp hồ sơ JSON.");
    }
  };

  const handleResetFullUserProfile = () => {
    const nextCfg = { ...DEFAULT_VR_DESK_CONFIG };
    const nextPrefs = { ...DEFAULT_USER_PREFS };
    const nextPrompts = [...DEFAULT_QUICK_PROMPTS];
    const freshLayout = createDefaultWindowLayout();
    const freshMulti = createDefaultMultiScreenState();
    setVrConfig(nextCfg);
    saveVRDeskConfig(me.email, nextCfg);
    setUserPrefs(nextPrefs);
    saveUserPreferences(me.email, nextPrefs);
    setQuickPrompts(nextPrompts);
    saveQuickPrompts(me.email, nextPrompts);
    setWindowLayout(freshLayout);
    saveWindowLayout(me.email, freshLayout);
    setMultiScreen(freshMulti);
    saveMultiScreenState(me.email, freshMulti);
    setWidgets([]);
    saveDeskWidgets(me.email, []);
    setCustomWidgetDefs([]);
    saveCustomWidgetDefs(me.email, []);
    setLeftOpen(true);
    setCenterOpen(true);
    setRightOpen(true);
    setFocusWin("none");
    focusAudio.stop();
    void deleteRemoteDeskProfile();
    showToast("Đã đặt lại toàn bộ cấu hình cá nhân về mặc định.");
  };

  const buildCurrentBundle = useCallback((): DeskUserProfileBundle => {
    const nowIso = new Date().toISOString();
    return {
      version: 1,
      exportedAt: nowIso,
      updatedAt: nowIso,
      userKey: me.email,
      vrConfig,
      userPrefs,
      quickPrompts,
      presets,
      windowLayout,
      multiScreen,
      widgets,
      customWidgets: customWidgetDefs,
      todos,
      notes,
    };
  }, [customWidgetDefs, me.email, multiScreen, notes, presets, quickPrompts, todos, userPrefs, vrConfig, widgets, windowLayout]);

  useEffect(() => {
    const tid = window.setTimeout(() => saveMultiScreenState(me.email, multiScreen), 180);
    return () => window.clearTimeout(tid);
  }, [me.email, multiScreen]);

  useEffect(() => {
    const tid = window.setTimeout(() => saveDeskWidgets(me.email, widgets), 180);
    return () => window.clearTimeout(tid);
  }, [me.email, widgets]);

  useEffect(() => {
    const tid = window.setTimeout(() => saveCustomWidgetDefs(me.email, customWidgetDefs), 180);
    return () => window.clearTimeout(tid);
  }, [customWidgetDefs, me.email]);

  const updateMultiScreen = useCallback((updater: (prev: MultiScreenState) => MultiScreenState) => {
    setMultiScreen((prev) => updater(prev));
  }, []);

  const updateWidgets = useCallback((updater: (prev: DeskWidgetInstance[]) => DeskWidgetInstance[]) => {
    setWidgets((prev) => updater(prev));
  }, []);

  const updateCustomWidgetDefs = useCallback((updater: (prev: CustomWidgetDefinition[]) => CustomWidgetDefinition[]) => {
    setCustomWidgetDefs((prev) => updater(prev));
  }, []);

  const handleChangeMaxFullSlots = useCallback(
    (nextSlots: number) => {
      const clamped = clampMaxFullSlots(nextSlots);
      setMaxFullWidgetSlots(clamped);
      saveMaxFullSlots(me.email, clamped);
      showToast(`Số slot widget đầy đủ tối đa mỗi không gian: ${clamped}.`);
    },
    [me.email, showToast],
  );

  const handleAddWidget = useCallback(
    (type: DeskWidgetType, customDef?: CustomWidgetDefinition) => {
      if (widgets.length >= MAX_WIDGET_INSTANCES) {
        showToast(`Đã đạt trần ${MAX_WIDGET_INSTANCES} widget — gỡ bớt widget cũ trước khi gắn thêm.`);
        return;
      }
      const rect = (stageRef.current ?? viewportRef.current)?.getBoundingClientRect();
      const stageW = rect?.width ?? 1360;
      const stageH = rect?.height ?? 700;
      setWorkMode(true);
      const res = spawnDeskWidget(
        widgets,
        type,
        multiScreen.activeWorkspace,
        stageW,
        stageH,
        vrConfig.snapToGrid,
        customDef,
        maxFullWidgetSlots,
      );
      setWidgets(res.widgets);
      if (res.created.displayMode === "minimal") {
        showToast(`Đã đủ ${maxFullWidgetSlots} slot đầy đủ — widget mới nằm gọn trong khay Minimal.`);
      } else {
        showToast(customDef ? `Đã gắn widget riêng: ${customDef.title}` : "Đã gắn widget lên bàn làm việc.");
      }
    },
    [maxFullWidgetSlots, multiScreen.activeWorkspace, showToast, vrConfig.snapToGrid, widgets],
  );

  const handlePromoteWidget = useCallback(
    (id: string) => {
      const res = promoteWidgetToFull(widgets, id, multiScreen.activeWorkspace, maxFullWidgetSlots);
      if (res.blockedByLocked) {
        showToast(`Cả ${maxFullWidgetSlots} slot đầy đủ đều đang khóa — mở khóa hoặc thu gọn 1 widget trước.`);
        return;
      }
      setWidgets(res.widgets);
      if (res.swappedOutId) {
        const old = widgets.find((x) => x.id === res.swappedOutId);
        if (old) {
          const def = old.customDefId ? customWidgetDefs.find((d) => d.id === old.customDefId) : null;
          const swappedTitle = getWidgetMeta(old.type, def).title;
          showToast(`Đã thu gọn "${swappedTitle}" vào khay Minimal để nhường slot đầy đủ.`);
        }
      }
    },
    [customWidgetDefs, maxFullWidgetSlots, multiScreen.activeWorkspace, showToast, widgets],
  );

  const handleMinimizeWidget = useCallback(
    (id: string) => {
      setWidgets((prev) => minimizeWidget(prev, id));
      showToast("Đã thu gọn widget vào khay Minimal.");
    },
    [showToast],
  );

  const handleCreateCustomWidgetDef = useCallback(
    (def: CustomWidgetDefinition, mountNow: boolean) => {
      if (customWidgetDefs.length >= MAX_CUSTOM_WIDGET_DEFS) {
        showToast(`Đã đạt trần ${MAX_CUSTOM_WIDGET_DEFS} widget tự tạo — xóa bớt trước khi tạo thêm.`);
        return;
      }
      setCustomWidgetDefs((prev) => [def, ...prev]);
      if (mountNow) {
        handleAddWidget("custom_addon", def);
        setWidgetGalleryOpen(false);
      } else {
        showToast(`Đã tạo widget riêng: ${def.title}`);
      }
    },
    [customWidgetDefs.length, handleAddWidget, showToast],
  );

  const handleDeleteCustomWidgetDef = useCallback(
    (defId: string) => {
      setCustomWidgetDefs((prev) => prev.filter((d) => d.id !== defId));
      setWidgets((prev) => prev.filter((w) => w.customDefId !== defId));
      showToast("Đã xóa widget riêng.");
    },
    [showToast],
  );

  const handleSpawnScreen = useCallback(
    (kind: ExtraScreenKind, botId?: string) => {
      const stageRect = stageRef.current?.getBoundingClientRect();
      const stageW = stageRect?.width ?? 1360;
      const stageH = stageRect?.height ?? 700;
      const targetBot = kind === "bot" ? bots.find((b) => b.id === botId) ?? bots[0] ?? null : null;
      const defaultTitleMap: Record<ExtraScreenKind, string> = {
        bot: targetBot ? targetBot.name : "Phiên Agent",
        inbox: "Hàng đợi ưu tiên",
        tasks: "Danh sách Task",
        tickets: "Bảng Ticket",
        dispatch: "Giao việc nhanh",
        notes: "Ghi chú nổi",
        tools: "Tiện ích tập trung",
      };
      setWorkMode(true);
      setSpawnMenuOpen(false);
      setMultiScreen((prev) => {
        const res = spawnExtraScreen(
          prev,
          { kind, title: defaultTitleMap[kind], botId: targetBot?.id },
          stageW,
          stageH,
          vrConfig.snapToGrid,
        );
        return res.state;
      });
      showToast(`Đã mở thêm màn: ${defaultTitleMap[kind]}`);
    },
    [bots, showToast, vrConfig.snapToGrid],
  );

  const handleTileExtraScreens = useCallback(() => {
    const stageRect = stageRef.current?.getBoundingClientRect();
    const stageW = stageRect?.width ?? 1360;
    const stageH = stageRect?.height ?? 700;
    setMultiScreen((prev) => tileScreensOnWorkspace(prev, stageW, stageH));
    showToast("Đã tự động xếp lưới các màn nổi.");
  }, [showToast]);

  const switchVirtualWorkspace = useCallback(
    (wsId: VirtualWorkspaceId) => {
      setMultiScreen((prev) => (prev.activeWorkspace === wsId ? prev : { ...prev, activeWorkspace: wsId }));
      setSpawnMenuOpen(false);
    },
    [],
  );

  const handleSpawnActiveBotGrid = useCallback(
    (botIds: string[]) => {
      if (botIds.length === 0) return;
      const rect = (stageRef.current ?? viewportRef.current)?.getBoundingClientRect();
      const stageW = rect?.width ?? 1360;
      const stageH = rect?.height ?? 700;
      setWorkMode(true);
      setMultiScreen((prev) => {
        let next = prev;
        const existingBotIds = new Set(
          prev.screens
            .filter((s) => s.kind === "bot" && (s.workspaceId === prev.activeWorkspace || s.pinnedAcrossWorkspaces))
            .map((s) => s.botId),
        );
        for (const id of botIds) {
          if (existingBotIds.has(id)) {
            next = {
              ...next,
              screens: next.screens.map((s) => (s.kind === "bot" && s.botId === id ? { ...s, minimized: false } : s)),
            };
            continue;
          }
          const bot = bots.find((b) => b.id === id);
          if (!bot) continue;
          next = spawnExtraScreen(next, { kind: "bot", title: bot.name, botId: bot.id }, stageW, stageH, vrConfig.snapToGrid).state;
        }
        return tileScreensOnWorkspace(next, stageW, stageH);
      });
      showToast(`Đã xếp lưới ${botIds.length} màn Agent trên không gian hiện tại.`);
    },
    [bots, showToast, vrConfig.snapToGrid],
  );

  const handleQuickFocusSweep = useCallback(() => {
    updateConfig({ quietMode: true });
    setTimerDurationMin(25);
    setTimerSeconds(25 * 60);
    setTimerRunning(true);
    setBulkLauncherOpen(false);
    showToast("Đã bật chế độ Im lặng và bắt đầu tập trung 25 phút.");
  }, [showToast, updateConfig]);

  const handleSyncNow = useCallback(async () => {
    setSyncStatus("syncing");
    const bundle = buildCurrentBundle();
    const res = await pushRemoteDeskProfile(bundle);
    if (res.ok) {
      if (res.updatedAt) saveLocalProfileUpdatedAt(me.email, res.updatedAt);
      setSyncStatus("synced");
      showToast("Đã đồng bộ cấu hình cá nhân lên máy chủ.");
    } else {
      setSyncStatus("local");
      showToast("Chưa thể kết nối máy chủ — dữ liệu vẫn đang lưu tại máy.");
    }
  }, [buildCurrentBundle, me.email, showToast]);

  // Debounced auto-sync to server whenever user customization changes
  useEffect(() => {
    if (!remoteHydratedRef.current) return undefined;
    if (skipNextSyncPushRef.current) {
      skipNextSyncPushRef.current = false;
      return undefined;
    }
    const timerId = window.setTimeout(() => {
      const bundle = buildCurrentBundle();
      void pushRemoteDeskProfile(bundle).then((res) => {
        if (res.ok) {
          if (res.updatedAt) saveLocalProfileUpdatedAt(me.email, res.updatedAt);
          setSyncStatus("synced");
        } else {
          setSyncStatus("local");
        }
      });
    }, 900);
    return () => window.clearTimeout(timerId);
  }, [buildCurrentBundle, me.email]);

  const resetConfig = useCallback(() => {
    const next = { ...DEFAULT_VR_DESK_CONFIG };
    setVrConfig(next);
    setLeftOpen(true);
    setCenterOpen(true);
    setRightOpen(true);
    setLeftTab(next.defaultLeftTab);
    setRightTab(next.defaultRightTab);
    setFocusWin("none");
    saveVRDeskConfig(me.email, next);
    setCameraPreset("vr");
    controllerRef.current?.setCameraPreset("vr");
  }, [me.email]);

  const openBotInSlot = useCallback(
    (botId: string, slot: "center" | "right", prefill?: string) => {
      onJumpBot(botId, true);
      setWorkMode(true);
      if (slot === "center") {
        setCenterBotOverride(botId);
        setCenterOpen(true);
        if (prefill) {
          setCenterPrefill((prev) => ({ text: prefill, version: prev.version + 1 }));
        }
        if (focusWin === "left" || focusWin === "right") setFocusWin("center");
      } else {
        setRightBotOverride(botId);
        setRightTab("session");
        setRightOpen(true);
        if (focusWin === "left" || focusWin === "center") setFocusWin("right");
      }
    },
    [focusWin, onJumpBot],
  );

  const swapCenterAndRight = useCallback(() => {
    const cId = centerBot?.id ?? null;
    const rId = rightBot?.id ?? null;
    if (!cId && !rId) return;
    setCenterBotOverride(rId);
    setRightBotOverride(cId);
    setCenterOpen(true);
    setRightOpen(true);
    setRightTab("session");
  }, [centerBot?.id, rightBot?.id]);

  // Todo & note persistence handlers
  const handleAddTodo = (text: string) => {
    const next = [{ id: `t_${Date.now()}`, text, done: false }, ...todos];
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleToggleTodo = (id: string) => {
    const next = todos.map((x) => (x.id === id ? { ...x, done: !x.done } : x));
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleDeleteTodo = (id: string) => {
    const next = todos.filter((x) => x.id !== id);
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleClearDoneTodos = () => {
    const next = todos.filter((x) => !x.done);
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleChangeNotes = (text: string) => {
    setNotes(text);
    saveDeskNotes(me.email, text);
  };

  // Ref callbacks for Three.js 3D inspect-mode monitor clicks
  const handleSelectScreenRef = useRef<(slotIndex: number) => void>(() => {});
  const handleClickWingRef = useRef<(side: "left" | "right") => void>(() => {});
  useEffect(() => {
    handleSelectScreenRef.current = (slotIndex: number) => {
      const panel = deskState.panels[slotIndex];
      const bot = panel ? botMap.get(panel.botId) : bots[slotIndex];
      if (bot) setCenterBotOverride(bot.id);
      setWorkMode(true);
      setCenterOpen(true);
      setFocusWin("none");
    };
    handleClickWingRef.current = (side: "left" | "right") => {
      setWorkMode(true);
      if (side === "left") {
        setLeftOpen(true);
        setLeftTab("inbox");
      } else {
        setRightOpen(true);
        setRightTab("dispatch");
      }
      setFocusWin("none");
    };
  }, [botMap, bots, deskState.panels]);

  // Mount Three.js VRDeskController once
  useEffect(() => {
    const el = mountRef.current;
    if (!el) return;
    const controller = new VRDeskController(el, {
      onSelectScreen: (slotIndex) => handleSelectScreenRef.current(slotIndex),
      onClickWing: (side) => handleClickWingRef.current(side),
      onHoverChange: (label) => setHoverLabel(label),
      onContextLost: (lost) => setContextLost(lost),
    });
    controllerRef.current = controller;
    const initial = loadVRDeskConfig(me.email);
    controller.applyCustomConfig(
      initial.autoEnvByTime ? { ...initial, environment: getAutoEnvironmentByHour(new Date().getHours()) } : initial,
    );
    controller.setCockpitActive(true);
    return () => {
      controller.dispose();
      controllerRef.current = null;
    };
  }, [me.email]);

  useEffect(() => {
    controllerRef.current?.applyCustomConfig(
      vrConfig.autoEnvByTime
        ? { ...vrConfig, environment: getAutoEnvironmentByHour(new Date().getHours()) }
        : vrConfig,
    );
  }, [vrConfig]);

  useEffect(() => {
    controllerRef.current?.setCockpitActive(workMode);
    if (!workMode) setFocusWin("none");
  }, [workMode]);

  // Sync spatial screen textures for 3D inspect mode
  const spatialPayload = useMemo(() => {
    const screens: SpatialScreenData[] = [];
    for (let i = 0; i < 3; i++) {
      const panel: DeskPanelItem | undefined = deskState.panels[i];
      const bot = panel ? botMap.get(panel.botId) : bots[i];
      const botGates = bot
        ? gates.filter((g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === bot.id)
        : [];
      const bodyLines: string[] = [];
      if (bot?.activeTask?.title) bodyLines.push(`> ${bot.activeTask.title}`);
      if (bot?.taskCounts) bodyLines.push(`Đang chạy: ${bot.taskCounts.active} · Chờ: ${bot.taskCounts.queued}`);
      if (botGates.length > 0) bodyLines.push(`! ${botGates.length} gate chờ duyệt`);
      if (bodyLines.length === 0) bodyLines.push(bot ? "Nhấn để mở phiên trong không gian VR" : "Chưa gán agent");
      screens.push({
        slotIndex: i,
        title: bot?.name ?? `Màn hình ${i + 1}`,
        subtitle: bot ? (bot.repo ? `${bot.kind} · ${bot.repo}` : bot.kind) : "Khung trống",
        status: bot?.status ?? "idle",
        kind: bot?.kind ?? "empty",
        bodyLines: bodyLines.slice(0, 4),
        accentColor: vrConfig.accentColor,
        isEmpty: !bot,
        isActive: i === 0,
        isPinned: panel?.pinned,
        gateCount: botGates.length,
      });
    }
    return {
      screens,
      wings: { gates, bots, issueCount, activeBotId: centerBot?.id ?? null },
    };
  }, [botMap, bots, centerBot?.id, deskState.panels, gates, issueCount, sessionToBotId, vrConfig.accentColor]);

  useEffect(() => {
    controllerRef.current?.setState(spatialPayload);
  }, [spatialPayload]);

  // Synchronized subtle head-track parallax across 3D desk backdrop + floating spatial UI
  const handleStagePointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (deskViewMode === "os" || !workMode || !vrConfig.headTrack || focusWin !== "none") {
        controllerRef.current?.setParallaxNormalized(0, 0);
        if (cockpitRef.current) cockpitRef.current.style.transform = `scale(${vrConfig.uiScale})`;
        return;
      }
      const rect = e.currentTarget.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      const ny = ((e.clientY - rect.top) / rect.height) * 2 - 1;
      controllerRef.current?.setParallaxNormalized(nx, ny);
      if (cockpitRef.current) {
        const tx = (-nx * 10).toFixed(1);
        const ty = (-ny * 6).toFixed(1);
        const ry = (nx * 1.4).toFixed(2);
        const rx = (-ny * 0.9).toFixed(2);
        cockpitRef.current.style.transform = `scale(${vrConfig.uiScale}) translate3d(${tx}px, ${ty}px, 0) rotateY(${ry}deg) rotateX(${rx}deg)`;
      }
    },
    [deskViewMode, focusWin, vrConfig.headTrack, vrConfig.uiScale, workMode],
  );

  const handleStagePointerLeave = useCallback(() => {
    controllerRef.current?.setParallaxNormalized(0, 0);
    if (cockpitRef.current) cockpitRef.current.style.transform = `scale(${vrConfig.uiScale})`;
  }, [vrConfig.uiScale]);

  // Full workstation keyboard shortcuts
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
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
        return;
      }
      if (e.key === "Escape") {
        if (paletteOpen) setPaletteOpen(false);
        else if (promptLibraryOpen) setPromptLibraryOpen(false);
        else if (briefingOpen) setBriefingOpen(false);
        else if (widgetGalleryOpen) setWidgetGalleryOpen(false);
        else if (bulkLauncherOpen) setBulkLauncherOpen(false);
        else if (broadcastConfirm) setBroadcastConfirm(false);
        else if (broadcastOpen) setBroadcastOpen(false);
        else if (spawnMenuOpen) setSpawnMenuOpen(false);
        else if (customPopoverOpen) setCustomPopoverOpen(false);
        else if (focusWin !== "none") setFocusWin("none");
        return;
      }
      if (inField) return;
      if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        setPaletteOpen(true);
        return;
      }
      if (e.key === "h" || e.key === "H") {
        setDockCollapsed((v) => !v);
        setCustomPopoverOpen(false);
        setSpawnMenuOpen(false);
        return;
      }
      if (e.key === "f" || e.key === "F") {
        setWorkMode(true);
        setFocusWin((f) => (f === "center" ? "none" : "center"));
        return;
      }
      if (e.key === "m" || e.key === "M") {
        updateConfig({ quietMode: !vrConfig.quietMode });
        return;
      }
      if (e.key === "l" || e.key === "L") {
        updateConfig({ freeLayout: !vrConfig.freeLayout });
        setFocusWin("none");
        return;
      }
      if (e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey && (e.code === "KeyB" || e.key.toLowerCase() === "b")) {
        e.preventDefault();
        setBulkLauncherOpen((v) => !v);
        return;
      }
      if (e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey && (e.code === "KeyW" || e.key.toLowerCase() === "w")) {
        e.preventDefault();
        setWidgetGalleryOpen((v) => !v);
        return;
      }
      if (e.altKey && e.shiftKey && !e.metaKey && !e.ctrlKey) {
        if (e.code === "Digit1" || e.key === "1" || e.key === "!") {
          e.preventDefault();
          switchVirtualWorkspace("ws1");
          return;
        }
        if (e.code === "Digit2" || e.key === "2" || e.key === "@") {
          e.preventDefault();
          switchVirtualWorkspace("ws2");
          return;
        }
        if (e.code === "Digit3" || e.key === "3" || e.key === "#") {
          e.preventDefault();
          switchVirtualWorkspace("ws3");
          return;
        }
      }
      if (e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
        if (e.key === "1") {
          e.preventDefault();
          setLeftOpen((v) => !v);
        } else if (e.key === "2") {
          e.preventDefault();
          setCenterOpen((v) => !v);
        } else if (e.key === "3") {
          e.preventDefault();
          setRightOpen((v) => !v);
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    briefingOpen,
    broadcastConfirm,
    broadcastOpen,
    bulkLauncherOpen,
    customPopoverOpen,
    focusWin,
    paletteOpen,
    promptLibraryOpen,
    spawnMenuOpen,
    switchVirtualWorkspace,
    updateConfig,
    vrConfig.freeLayout,
    vrConfig.quietMode,
    widgetGalleryOpen,
  ]);

  const handleCameraPreset = (preset: VRCameraPresetId) => {
    setCameraPreset(preset);
    controllerRef.current?.setCameraPreset(preset);
  };

  const handleResolveGateInline = async (gate: PendingGate, resolution: string) => {
    setResolvingGateId(gate.gateId);
    try {
      await onResolveGate(gate, resolution);
      showToast(resolution === "approve" ? "Đã duyệt gate." : "Đã từ chối gate.");
    } finally {
      setResolvingGateId(null);
    }
  };

  const handleQuickDispatchSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const spec = dispatchSpec.trim();
    if (!spec || !effectiveDispatchBotId || !onDispatchTask || dispatchBusy) return;
    setDispatchBusy(true);
    setDispatchNote(null);
    try {
      await onDispatchTask({ title: dispatchTitle.trim() || undefined, spec, botId: effectiveDispatchBotId });
      setDispatchTitle("");
      setDispatchSpec("");
      setDispatchNote("Đã giao task thành công.");
      showToast("Đã giao task mới cho agent.");
      openBotInSlot(effectiveDispatchBotId, "center");
    } catch (err: unknown) {
      setDispatchNote(err instanceof Error ? err.message : String(err));
    } finally {
      setDispatchBusy(false);
    }
  };

  const handleBroadcastSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const text = broadcastText.trim();
    const selected = bots.filter((b) => broadcastTargets.includes(b.id));
    if (!text || selected.length === 0 || broadcastBusy) return;
    const hitsTerminal = selected.some((b) => b.kind === "terminal");
    if (hitsTerminal && isRiskyTerminalCommand(text).risky && !broadcastConfirm) {
      setBroadcastConfirm(true);
      return;
    }
    setBroadcastConfirm(false);
    setBroadcastBusy(true);
    let okCount = 0;
    await Promise.all(
      selected.map(async (b) => {
        const sid = b.sessions?.[0]?.sessionId ?? b.id;
        try {
          await sendChat(sid, text);
          okCount += 1;
        } catch {
          /* counted in summary */
        }
      }),
    );
    setBroadcastBusy(false);
    setBroadcastText("");
    setRefreshTick((t) => t + 1);
    showToast(`Đã gửi lệnh hàng loạt: ${okCount}/${selected.length} agent.`);
  };

  const allCollapsed = !leftOpen && !centerOpen && !rightOpen;
  const toggleAllWindows = () => {
    if (allCollapsed) {
      setWorkMode(true);
      setLeftOpen(true);
      setCenterOpen(true);
      setRightOpen(true);
      setFocusWin("none");
    } else {
      setLeftOpen(false);
      setCenterOpen(false);
      setRightOpen(false);
      setFocusWin("none");
    }
  };

  const enabledLeftTabs = useMemo(() => {
    const list: Array<{ id: LeftTabId; label: string }> = [];
    if (vrConfig.showInboxTab) list.push({ id: "inbox", label: inboxBadge > 0 ? `Việc (${inboxBadge})` : "Việc" });
    if (vrConfig.showBotsTab) list.push({ id: "bots", label: `Bot (${bots.length})` });
    if (vrConfig.showTasksTab) list.push({ id: "tasks", label: `Task (${companyTasks.length})` });
    if (vrConfig.showTicketsTab) list.push({ id: "tickets", label: `Ticket (${tickets.length})` });
    return list;
  }, [
    bots.length,
    companyTasks.length,
    inboxBadge,
    tickets.length,
    vrConfig.showBotsTab,
    vrConfig.showInboxTab,
    vrConfig.showTasksTab,
    vrConfig.showTicketsTab,
  ]);

  const enabledRightTabs = useMemo(() => {
    const list: Array<{ id: RightTabId; label: string }> = [];
    if (vrConfig.showSecondSessionTab) list.push({ id: "session", label: "Phiên 2" });
    if (vrConfig.showDispatchTab) list.push({ id: "dispatch", label: "Giao việc" });
    if (vrConfig.showToolsTab) list.push({ id: "tools", label: "Tiện ích" });
    if (vrConfig.showCustomTab) list.push({ id: "customize", label: "Tùy chỉnh" });
    return list;
  }, [
    vrConfig.showCustomTab,
    vrConfig.showDispatchTab,
    vrConfig.showSecondSessionTab,
    vrConfig.showToolsTab,
  ]);

  const activeLeftTab: LeftTabId = enabledLeftTabs.some((t) => t.id === leftTab)
    ? leftTab
    : enabledLeftTabs[0]?.id ?? "inbox";
  const activeRightTab: RightTabId = enabledRightTabs.some((t) => t.id === rightTab)
    ? rightTab
    : enabledRightTabs[0]?.id ?? "dispatch";

  const leftAvailable = vrConfig.showLeftPanel && enabledLeftTabs.length > 0;
  const centerAvailable = vrConfig.showCenterPanel;
  const rightAvailable = vrConfig.showRightPanel && enabledRightTabs.length > 0;

  const curve = vrConfig.uiCurve;
  const showLeftFull = workMode && leftAvailable && ((focusWin === "none" && leftOpen) || focusWin === "left");
  const showCenterFull = workMode && centerAvailable && ((focusWin === "none" && centerOpen) || focusWin === "center");
  const showRightFull = workMode && rightAvailable && ((focusWin === "none" && rightOpen) || focusWin === "right");

  const isFree = vrConfig.freeLayout && focusWin === "none" && !isCompactScreen;

  const leftStyle: CSSProperties = isFree
    ? {
        background: glassBg(vrConfig.uiOpacity),
        left: windowLayout.left.x,
        top: windowLayout.left.y,
        width: windowLayout.left.width,
        height: windowLayout.left.height,
        zIndex: windowLayout.left.z,
      }
    : isCompactScreen
      ? {
          background: glassBg(vrConfig.uiOpacity),
          width: "min(92vw, 340px)",
          flex: "0 0 auto",
        }
      : {
          background: glassBg(vrConfig.uiOpacity),
          transform: focusWin === "left" ? "translateZ(26px) rotateY(0deg)" : `rotateY(${curve}deg) translateZ(-12px)`,
          width: focusWin === "left" ? "min(90vw, 840px)" : "clamp(250px, 22vw, 336px)",
        };

  const centerStyle: CSSProperties = isFree
    ? {
        background: glassBg(Math.min(0.97, vrConfig.uiOpacity + 0.02)),
        left: windowLayout.center.x,
        top: windowLayout.center.y,
        width: windowLayout.center.width,
        height: windowLayout.center.height,
        zIndex: windowLayout.center.z,
      }
    : isCompactScreen
      ? {
          background: glassBg(Math.min(0.97, vrConfig.uiOpacity + 0.02)),
          width: "min(94vw, 640px)",
          flex: "0 0 auto",
        }
      : {
          background: glassBg(Math.min(0.97, vrConfig.uiOpacity + 0.02)),
          transform: focusWin === "center" ? "translateZ(30px) rotateY(0deg)" : "translateZ(14px) rotateY(0deg)",
          flex: focusWin === "center" ? "0 1 1020px" : "1 1 460px",
          minWidth: focusWin === "center" ? "min(92vw, 680px)" : "min(100%, 320px)",
          maxWidth: focusWin === "center" ? "1080px" : "780px",
        };

  const rightStyle: CSSProperties = isFree
    ? {
        background: glassBg(vrConfig.uiOpacity),
        left: windowLayout.right.x,
        top: windowLayout.right.y,
        width: windowLayout.right.width,
        height: windowLayout.right.height,
        zIndex: windowLayout.right.z,
      }
    : isCompactScreen
      ? {
          background: glassBg(vrConfig.uiOpacity),
          width: "min(92vw, 360px)",
          flex: "0 0 auto",
        }
      : {
          background: glassBg(vrConfig.uiOpacity),
          transform: focusWin === "right" ? "translateZ(26px) rotateY(0deg)" : `rotateY(${-curve}deg) translateZ(-12px)`,
          width: focusWin === "right" ? "min(90vw, 860px)" : "clamp(260px, 24vw, 370px)",
        };

  const paletteActions = useMemo<PaletteAction[]>(
    () => [
      {
        id: "act-dispatch",
        group: "Thao tác",
        title: "Mở Giao việc nhanh",
        run: () => {
          setWorkMode(true);
          setRightOpen(true);
          setRightTab("dispatch");
        },
      },
      {
        id: "act-broadcast",
        group: "Thao tác",
        title: "Gửi lệnh hàng loạt tới nhiều agent",
        run: () => {
          setBroadcastTargets(bots.map((b) => b.id));
          setBroadcastOpen(true);
        },
      },
      {
        id: "act-tools",
        group: "Thao tác",
        title: "Mở Tiện ích (Pomodoro, Việc hôm nay, Ghi chú)",
        run: () => {
          setWorkMode(true);
          setRightOpen(true);
          setRightTab("tools");
        },
      },
      {
        id: "act-widgets",
        group: "Thao tác",
        title: "Mở Kho Widget & Add-ons tùy chỉnh (Alt+W)",
        run: () => setWidgetGalleryOpen(true),
      },
      {
        id: "act-bulk-launcher",
        group: "Thao tác",
        title: bulkLauncherOpen
          ? "Thu gọn bảng lệnh nhanh hàng loạt (Alt+B)"
          : "Mở bảng lệnh nhanh hàng loạt (Alt+B)",
        run: () => setBulkLauncherOpen((v) => !v),
      },
      {
        id: "act-prompts",
        group: "Thao tác",
        title: "Mở Thư viện lệnh mẫu cá nhân",
        run: () => setPromptLibraryOpen(true),
      },
      {
        id: "act-briefing",
        group: "Thao tác",
        title: "Mở Tóm tắt đầu ca / Báo cáo cuối ngày",
        run: () => setBriefingOpen(true),
      },
      {
        id: "act-quiet",
        group: "Chế độ xem",
        title: vrConfig.quietMode ? "Tắt chế độ im lặng tập trung" : "Bật chế độ im lặng tập trung (M)",
        run: () => updateConfig({ quietMode: !vrConfig.quietMode }),
      },
      {
        id: "act-freelayout",
        group: "Chế độ xem",
        title: vrConfig.freeLayout ? "Chuyển về 3 màn cong cố định" : "Bật kéo thả cửa sổ tự do (L)",
        run: () => {
          updateConfig({ freeLayout: !vrConfig.freeLayout });
          setFocusWin("none");
        },
      },
      {
        id: "act-pomo",
        group: "Thao tác",
        title: "Bắt đầu hẹn giờ tập trung 25 phút",
        run: () => {
          setTimerDurationMin(25);
          setTimerSeconds(25 * 60);
          setTimerRunning(true);
          showToast("Đã bắt đầu đếm giờ tập trung 25 phút.");
        },
      },
      {
        id: "act-selfheal",
        group: "Hệ thống",
        title: "Mở Self-Heal watchdog",
        run: onOpenSelfHeal,
      },
      {
        id: "act-preset-full",
        group: "Bố cục",
        title: "Chế độ Đầy đủ",
        run: () => applyDisplayPreset("full"),
      },
      {
        id: "act-preset-focus",
        group: "Bố cục",
        title: "Chế độ Tập trung",
        run: () => applyDisplayPreset("focus"),
      },
      {
        id: "act-preset-monitor",
        group: "Bố cục",
        title: "Chế độ Giám sát",
        run: () => applyDisplayPreset("monitor"),
      },
      {
        id: "act-3d",
        group: "Chế độ xem",
        title: workMode ? "Ngắm bàn 3D" : "Mở màn làm việc VR",
        run: () => setWorkMode((v) => !v),
      },
      {
        id: "act-spawn-bot",
        group: "Đa màn hình",
        title: "Mở thêm màn hình Agent nổi",
        run: () => handleSpawnScreen("bot"),
      },
      {
        id: "act-spawn-notes",
        group: "Đa màn hình",
        title: "Mở thêm màn hình Ghi chú nổi",
        run: () => handleSpawnScreen("notes"),
      },
      {
        id: "act-tile-screens",
        group: "Đa màn hình",
        title: "Tự động xếp lưới các màn nổi",
        run: handleTileExtraScreens,
      },
      {
        id: "act-ws-1",
        group: "Không gian ảo",
        title: `Chuyển Không gian 1: ${multiScreen.workspaceNames.ws1}`,
        run: () => switchVirtualWorkspace("ws1"),
      },
      {
        id: "act-ws-2",
        group: "Không gian ảo",
        title: `Chuyển Không gian 2: ${multiScreen.workspaceNames.ws2}`,
        run: () => switchVirtualWorkspace("ws2"),
      },
      {
        id: "act-ws-3",
        group: "Không gian ảo",
        title: `Chuyển Không gian 3: ${multiScreen.workspaceNames.ws3}`,
        run: () => switchVirtualWorkspace("ws3"),
      },
      {
        id: "act-2d",
        group: "Chế độ xem",
        title: "Chuyển sang giao diện 2D",
        run: onSwitchTo2D,
      },
    ],
    [
      applyDisplayPreset,
      bots,
      bulkLauncherOpen,
      handleSpawnScreen,
      handleTileExtraScreens,
      multiScreen.workspaceNames.ws1,
      multiScreen.workspaceNames.ws2,
      multiScreen.workspaceNames.ws3,
      onOpenSelfHeal,
      onSwitchTo2D,
      showToast,
      switchVirtualWorkspace,
      updateConfig,
      vrConfig.freeLayout,
      vrConfig.quietMode,
      workMode,
    ],
  );

  const renderCustomizeBody = () => (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-1.5 border-b border-white/10 pb-2">
        <div className="flex flex-wrap items-center gap-1">
          {(
            [
              { id: "display", label: "Hiển thị" },
              { id: "profile", label: "Cá nhân" },
              { id: "props", label: "Đồ trên bàn" },
              { id: "spatial", label: "Không gian UI" },
              { id: "material", label: "Mặt bàn" },
              { id: "env", label: "Cảnh quan" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setCustomTab(tab.id)}
              className={`whitespace-nowrap shrink-0 rounded-md border px-2 py-1 text-[11px] font-medium transition-colors ${
                customTab === tab.id
                  ? "border-sky-400/50 bg-sky-500/20 text-white"
                  : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
              }`}
              data-testid={`vr-custom-tab-${tab.id}`}
            >
              {tab.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={resetConfig}
          className="whitespace-nowrap shrink-0 rounded-md border border-white/12 px-2 py-1 text-[10.5px] text-slate-300 hover:bg-white/10 hover:text-white"
          data-testid="vr-custom-reset"
        >
          Đặt lại
        </button>
      </div>

      {customTab === "display" && (
        <div className="flex max-h-[54vh] flex-col gap-3 overflow-y-auto pr-0.5 text-[11px]">
          <div className="flex flex-col gap-1.5">
            <span className="font-medium text-slate-400">Chế độ bố trí nhanh</span>
            <div className="grid grid-cols-3 gap-1.5">
              {(
                [
                  { id: "full", label: "Đầy đủ" },
                  { id: "focus", label: "Tập trung" },
                  { id: "monitor", label: "Giám sát" },
                ] as const
              ).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => applyDisplayPreset(p.id)}
                  className="rounded-md border border-white/14 bg-white/6 px-2 py-1.5 font-medium text-slate-100 hover:border-cyan-400/50 hover:bg-cyan-500/18"
                  data-testid={`vr-preset-${p.id}`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="font-medium text-slate-400">Lưu cấu hình riêng của bạn</span>
            <div className="flex items-center gap-1.5">
              <input
                value={presetDraftName}
                onChange={(e) => setPresetDraftName(e.target.value)}
                placeholder="Tên mẫu (vd: Ca trực, Review)…"
                className="min-w-0 flex-1 rounded-md border border-white/12 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/60"
              />
              <button
                type="button"
                disabled={!presetDraftName.trim()}
                onClick={handleSaveCustomPreset}
                className="rounded-md border border-cyan-400/45 bg-cyan-500/20 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-cyan-500/30 disabled:opacity-45"
              >
                Lưu
              </button>
            </div>
            {presets.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {presets.map((p) => (
                  <div
                    key={p.id}
                    className="inline-flex items-center gap-1 rounded-md border border-white/12 bg-white/[0.04] px-2 py-0.5"
                  >
                    <button
                      type="button"
                      onClick={() => handleApplySavedPreset(p)}
                      className="text-[10.5px] font-medium text-cyan-200 hover:text-white"
                    >
                      {p.name}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteSavedPreset(p.id)}
                      aria-label={`Xóa mẫu ${p.name}`}
                      className="text-[11px] text-slate-500 hover:text-rose-300"
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="font-medium text-slate-400">Khung & thanh hiển thị</span>
            <div className="grid grid-cols-2 gap-1.5">
              {UI_PANEL_TOGGLES.map((item) => {
                const active = vrConfig[item.key];
                return (
                  <button
                    key={item.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => updateConfig({ [item.key]: !active })}
                    className={`flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 font-medium ${
                      active
                        ? "border-cyan-400/50 bg-cyan-500/18 text-white"
                        : "border-white/10 bg-white/[0.03] text-slate-400 hover:bg-white/8 hover:text-slate-200"
                    }`}
                    data-testid={`vr-display-${item.key}`}
                  >
                    <span className="truncate">{item.label}</span>
                    <span className="text-[10px] font-semibold">{active ? "Hiện" : "Ẩn"}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="font-medium text-slate-400">Chức năng trong các cửa sổ</span>
            <div className="grid grid-cols-2 gap-1.5">
              {UI_TAB_TOGGLES.map((item) => {
                const active = vrConfig[item.key];
                return (
                  <button
                    key={item.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => updateConfig({ [item.key]: !active })}
                    className={`flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 font-medium ${
                      active
                        ? "border-cyan-400/50 bg-cyan-500/18 text-white"
                        : "border-white/10 bg-white/[0.03] text-slate-400 hover:bg-white/8 hover:text-slate-200"
                    }`}
                    data-testid={`vr-display-${item.key}`}
                  >
                    <span className="truncate">{item.label}</span>
                    <span className="text-[10px] font-semibold">{active ? "Hiện" : "Ẩn"}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 pt-0.5">
            <label className="flex flex-col gap-1 text-slate-300">
              <span className="text-[10.5px] text-slate-400">Mở sẵn bên trái</span>
              <select
                value={vrConfig.defaultLeftTab}
                onChange={(e) => updateConfig({ defaultLeftTab: e.target.value as LeftTabId })}
                className="rounded-md border border-white/12 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 outline-none focus:border-cyan-400/60"
              >
                <option value="inbox">Việc & Gates</option>
                <option value="bots">Bot / Agent</option>
                <option value="tasks">Task</option>
                <option value="tickets">Ticket</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-slate-300">
              <span className="text-[10.5px] text-slate-400">Mở sẵn bên phải</span>
              <select
                value={vrConfig.defaultRightTab}
                onChange={(e) => updateConfig({ defaultRightTab: e.target.value as RightTabId })}
                className="rounded-md border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-[11px] text-slate-100 outline-none focus:border-sky-400/60"
              >
                <option value="dispatch">Giao việc nhanh</option>
                <option value="session">Phiên 2</option>
                <option value="tools">Tiện ích</option>
                <option value="customize">Tùy chỉnh</option>
              </select>
            </label>
          </div>
          {vrConfig.freeLayout && (
            <button
              type="button"
              onClick={handleResetWindowLayout}
              className="rounded-md border border-slate-200/14 bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-medium text-slate-200 hover:bg-white/10"
            >
              Sắp xếp lại vị trí 3 cửa sổ tự do
            </button>
          )}
        </div>
      )}

      {customTab === "profile" && (
        <div className="flex max-h-[54vh] flex-col gap-3 overflow-y-auto pr-0.5 text-[11px]">
          <div className="rounded-xl border border-slate-200/10 bg-white/[0.03] p-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[10.5px] text-slate-400">Tài khoản đang lưu riêng</div>
              <button
                type="button"
                disabled={syncStatus === "syncing"}
                onClick={() => void handleSyncNow()}
                className="rounded border border-sky-400/35 bg-sky-500/14 px-2 py-0.5 text-[10px] font-medium text-sky-100 hover:bg-sky-500/24 disabled:opacity-50"
                data-testid="vr-profile-sync-now"
              >
                {syncStatus === "syncing" ? "Đang đồng bộ…" : "Đồng bộ ngay"}
              </button>
            </div>
            <div className="mt-0.5 truncate font-mono text-[11.5px] font-semibold text-sky-200">
              {me.email || "local-user"}
            </div>
            <p className="mt-1 text-[10.5px] leading-relaxed text-slate-400">
              {syncStatus === "synced"
                ? "Đã đồng bộ máy chủ — cấu hình tự cập nhật khi bạn đăng nhập trên máy khác."
                : syncStatus === "local"
                  ? "Đang lưu riêng trên trình duyệt này (chưa kết nối máy chủ đồng bộ)."
                  : "Toàn bộ bố cục, lệnh mẫu, ngưỡng SLA, âm thanh nền, ghi chú và việc hôm nay được tách riêng theo tài khoản."}
            </p>
          </div>

          <label className="flex flex-col gap-1 text-slate-300">
            <span className="text-[10.5px] text-slate-400">Tên hiển thị cá nhân (dùng trong báo cáo & lệnh mẫu)</span>
            <input
              value={userPrefs.displayName}
              onChange={(e) => updateUserPrefs({ displayName: e.target.value })}
              placeholder={me.email?.split("@")[0] || "Tên của bạn…"}
              className="rounded-md border border-slate-200/12 bg-[#0f172a] px-2.5 py-1.5 text-[11.5px] text-slate-100 outline-none focus:border-sky-400/60"
              data-testid="vr-profile-display-name"
            />
          </label>

          <div className="grid grid-cols-3 gap-2">
            <label className="flex flex-col gap-1 text-slate-300">
              <span className="text-[10px] text-slate-400">Cảnh báo Gate (p)</span>
              <input
                type="number"
                min={1}
                max={240}
                value={userPrefs.gateWarnMin}
                onChange={(e) => updateUserPrefs({ gateWarnMin: Math.max(1, Number(e.target.value) || 15) })}
                className="rounded-md border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-[11px] tabular-nums text-slate-100 outline-none focus:border-sky-400/60"
              />
            </label>
            <label className="flex flex-col gap-1 text-slate-300">
              <span className="text-[10px] text-slate-400">Hạn SLA Gate (p)</span>
              <input
                type="number"
                min={5}
                max={480}
                value={userPrefs.gateSlaMin}
                onChange={(e) => updateUserPrefs({ gateSlaMin: Math.max(5, Number(e.target.value) || 30) })}
                className="rounded-md border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-[11px] tabular-nums text-slate-100 outline-none focus:border-sky-400/60"
              />
            </label>
            <label className="flex flex-col gap-1 text-slate-300">
              <span className="text-[10px] text-slate-400">Nhắc nghỉ (p)</span>
              <input
                type="number"
                min={15}
                max={180}
                value={userPrefs.breakIntervalMin}
                onChange={(e) => updateUserPrefs({ breakIntervalMin: Math.max(15, Number(e.target.value) || 50) })}
                className="rounded-md border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-[11px] tabular-nums text-slate-100 outline-none focus:border-sky-400/60"
              />
            </label>
          </div>

          <div className="flex flex-col gap-1.5 border-t border-slate-200/10 pt-2.5">
            <span className="text-[10.5px] font-medium text-slate-400">Tên 3 không gian làm việc ảo (Alt+Shift+1/2/3)</span>
            <div className="grid grid-cols-3 gap-1.5">
              {WORKSPACE_IDS.map((wsId, idx) => (
                <label key={wsId} className="flex flex-col gap-0.5 text-slate-400">
                  <span className="text-[9.5px]">{`KG ${idx + 1}`}</span>
                  <input
                    value={multiScreen.workspaceNames[wsId]}
                    maxLength={24}
                    onChange={(e) => {
                      const val = e.target.value;
                      updateMultiScreen((prev) => ({
                        ...prev,
                        workspaceNames: { ...prev.workspaceNames, [wsId]: val },
                      }));
                    }}
                    className="rounded-md border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-[10.5px] text-slate-100 outline-none focus:border-sky-400/60"
                  />
                </label>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-1.5 border-t border-slate-200/10 pt-2.5">
            <span className="text-[10.5px] font-medium text-slate-400">Sao lưu & chuyển hồ sơ</span>
            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                onClick={handleExportProfile}
                className="rounded-md border border-sky-400/40 bg-sky-500/16 px-2.5 py-1.5 font-medium text-sky-100 hover:bg-sky-500/26"
                data-testid="vr-profile-export"
              >
                Xuất JSON
              </button>
              <button
                type="button"
                onClick={() => importInputRef.current?.click()}
                className="rounded-md border border-slate-200/14 bg-white/[0.04] px-2.5 py-1.5 font-medium text-slate-100 hover:bg-white/10"
                data-testid="vr-profile-import"
              >
                Nhập JSON
              </button>
            </div>
            <button
              type="button"
              onClick={handleResetFullUserProfile}
              className="mt-0.5 rounded-md border border-rose-400/25 bg-rose-500/[0.08] px-2.5 py-1.5 text-[11px] text-rose-200 hover:bg-rose-500/18"
            >
              Đặt lại toàn bộ cá nhân hóa của tôi
            </button>
          </div>
        </div>
      )}

      {customTab === "props" && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium text-slate-400">Thiết bị trên mặt bàn</span>
            <div className="grid grid-cols-2 gap-1.5">
              {DESK_GEAR_TOGGLES.map((item) => {
                const active = vrConfig[item.key];
                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => updateConfig({ [item.key]: !active })}
                    aria-pressed={active}
                    className={`flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-[11px] font-medium ${
                      active
                        ? "border-cyan-400/50 bg-cyan-500/18 text-white"
                        : "border-white/10 bg-white/[0.03] text-slate-400 hover:bg-white/8 hover:text-slate-200"
                    }`}
                    data-testid={`vr-prop-${item.key}`}
                  >
                    <span className="truncate">{item.label}</span>
                    <span className="text-[10px] font-semibold">{active ? "Hiện" : "Ẩn"}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium text-slate-400">Phụ kiện & nội thất</span>
            <div className="grid grid-cols-2 gap-1.5">
              {PROP_TOGGLES.map((prop) => {
                const active = vrConfig[prop.key];
                return (
                  <button
                    key={prop.key}
                    type="button"
                    onClick={() => updateConfig({ [prop.key]: !active })}
                    aria-pressed={active}
                    className={`flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 text-[11px] font-medium ${
                      active
                        ? "border-cyan-400/50 bg-cyan-500/18 text-white"
                        : "border-white/10 bg-white/[0.03] text-slate-400 hover:bg-white/8 hover:text-slate-200"
                    }`}
                    data-testid={`vr-prop-${prop.key}`}
                  >
                    <span className="truncate">{prop.label}</span>
                    <span className="text-[10px] font-semibold">{active ? "Hiện" : "Ẩn"}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <label className="flex flex-col gap-1 text-[11px] text-slate-300">
            <span className="flex justify-between">
              <span>Độ sáng đèn bàn</span>
              <span className="font-mono text-slate-100 tabular-nums">
                {`${Math.round((vrConfig.lampBrightness / 2.5) * 100)}%`}
              </span>
            </span>
            <input
              type="range"
              min={0}
              max={2.5}
              step={0.05}
              value={vrConfig.lampBrightness}
              onChange={(e) => updateConfig({ lampBrightness: Number(e.target.value) })}
              className="accent-cyan-400"
              data-testid="vr-slider-lamp"
            />
          </label>
        </div>
      )}

      {customTab === "spatial" && (
        <div className="flex flex-col gap-2.5 text-[11px] text-slate-300">
          <label className="flex flex-col gap-1">
            <span className="flex justify-between">
              <span>Độ cong màn hình trước mặt</span>
              <span className="font-mono text-slate-100 tabular-nums">{`${vrConfig.uiCurve}°`}</span>
            </span>
            <input
              type="range"
              min={0}
              max={24}
              step={1}
              value={vrConfig.uiCurve}
              onChange={(e) => updateConfig({ uiCurve: Number(e.target.value) })}
              className="accent-cyan-400"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="flex justify-between">
              <span>Kích thước cửa sổ nổi</span>
              <span className="font-mono text-slate-100 tabular-nums">{`${Math.round(vrConfig.uiScale * 100)}%`}</span>
            </span>
            <input
              type="range"
              min={0.86}
              max={1.1}
              step={0.01}
              value={vrConfig.uiScale}
              onChange={(e) => updateConfig({ uiScale: Number(e.target.value) })}
              className="accent-cyan-400"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="flex justify-between">
              <span>Độ đặc mặt kính UI</span>
              <span className="font-mono text-slate-100 tabular-nums">{`${Math.round(vrConfig.uiOpacity * 100)}%`}</span>
            </span>
            <input
              type="range"
              min={0.78}
              max={0.98}
              step={0.01}
              value={vrConfig.uiOpacity}
              onChange={(e) => updateConfig({ uiOpacity: Number(e.target.value) })}
              className="accent-cyan-400"
            />
          </label>
          <div className="flex flex-wrap gap-1.5 pt-1">
            <button
              type="button"
              aria-pressed={vrConfig.headTrack}
              onClick={() => updateConfig({ headTrack: !vrConfig.headTrack })}
              className={`rounded-md border px-2.5 py-1 text-[11px] font-medium ${
                vrConfig.headTrack ? "border-cyan-400/50 bg-cyan-500/20 text-white" : "border-white/12 bg-white/5 text-slate-300"
              }`}
            >
              {`Theo mắt: ${vrConfig.headTrack ? "Bật" : "Tắt"}`}
            </button>
            <button
              type="button"
              aria-pressed={vrConfig.showVisor}
              onClick={() => updateConfig({ showVisor: !vrConfig.showVisor })}
              className={`rounded-md border px-2.5 py-1 text-[11px] font-medium ${
                vrConfig.showVisor ? "border-cyan-400/50 bg-cyan-500/20 text-white" : "border-white/12 bg-white/5 text-slate-300"
              }`}
            >
              {`Khung kính VR: ${vrConfig.showVisor ? "Bật" : "Tắt"}`}
            </button>
          </div>
          {!workMode && (
            <div className="pt-1">
              <div className="mb-1 text-[10.5px] text-slate-400">Bố cục màn 3D trên bàn</div>
              <div className="flex flex-wrap gap-1">
                {LAYOUT_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => updateConfig({ screenLayout: opt.id })}
                    className={`rounded-md border px-2 py-1 text-[10.5px] font-medium ${
                      vrConfig.screenLayout === opt.id
                        ? "border-cyan-400/55 bg-cyan-500/20 text-white"
                        : "border-white/12 bg-white/5 text-slate-300"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {customTab === "material" && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium text-slate-400">Chất liệu mặt bàn</span>
            <div className="grid grid-cols-2 gap-1.5">
              {FINISH_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => updateConfig({ deskFinish: opt.id })}
                  className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-[11px] font-medium ${
                    vrConfig.deskFinish === opt.id
                      ? "border-cyan-400/60 bg-cyan-500/20 text-white"
                      : "border-white/12 bg-white/5 text-slate-200 hover:bg-white/10"
                  }`}
                >
                  <span className="h-3.5 w-3.5 shrink-0 rounded-sm border border-white/25" style={{ backgroundColor: opt.swatch }} />
                  <span className="truncate">{opt.label}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <span className="text-[11px] font-medium text-slate-400">Màu LED viền</span>
            <div className="flex flex-wrap items-center gap-2">
              {ACCENT_SWATCHES.map((sw) => (
                <button
                  key={sw.color}
                  type="button"
                  title={sw.label}
                  aria-label={sw.label}
                  onClick={() => updateConfig({ accentColor: sw.color, statusAwareLed: false })}
                  className={`h-6 w-6 rounded-full border-2 transition-transform ${
                    vrConfig.accentColor.toLowerCase() === sw.color ? "scale-110 border-white" : "border-white/25 hover:scale-105"
                  }`}
                  style={{ backgroundColor: sw.color }}
                />
              ))}
            </div>
            <button
              type="button"
              aria-pressed={vrConfig.statusAwareLed}
              onClick={() => updateConfig({ statusAwareLed: !vrConfig.statusAwareLed })}
              className={`mt-1 w-fit rounded-md border px-2.5 py-1 text-[11px] font-medium ${
                vrConfig.statusAwareLed ? "border-cyan-400/50 bg-cyan-500/20 text-white" : "border-white/12 bg-white/5 text-slate-300"
              }`}
            >
              {`LED báo trạng thái hệ thống: ${vrConfig.statusAwareLed ? "Bật" : "Tắt"}`}
            </button>
          </div>
          <label className="flex flex-col gap-1 text-[11px] text-slate-300">
            <span className="flex justify-between">
              <span>Chiều cao bàn</span>
              <span className="font-mono text-slate-100 tabular-nums">{`${Math.round(vrConfig.deskHeight * 100)} cm`}</span>
            </span>
            <input
              type="range"
              min={0.7}
              max={0.86}
              step={0.01}
              value={vrConfig.deskHeight}
              onChange={(e) => updateConfig({ deskHeight: Number(e.target.value) })}
              className="accent-cyan-400"
            />
          </label>
        </div>
      )}

      {customTab === "env" && (
        <div className="flex flex-col gap-2">
          <span className="text-[11px] font-medium text-slate-400">Không gian xung quanh</span>
          {ENV_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => updateConfig({ environment: opt.id, autoEnvByTime: false })}
              className={`flex items-center gap-2 rounded-md border px-3 py-2 text-[11.5px] font-medium ${
                !vrConfig.autoEnvByTime && vrConfig.environment === opt.id
                  ? "border-cyan-400/60 bg-cyan-500/20 text-white"
                  : "border-white/12 bg-white/5 text-slate-200 hover:bg-white/10"
              }`}
            >
              <span className="h-3.5 w-3.5 shrink-0 rounded-sm border border-white/25" style={{ backgroundColor: opt.swatch }} />
              <span>{opt.label}</span>
            </button>
          ))}
          <button
            type="button"
            aria-pressed={vrConfig.autoEnvByTime}
            onClick={() => updateConfig({ autoEnvByTime: !vrConfig.autoEnvByTime })}
            className={`mt-1 rounded-md border px-3 py-2 text-left text-[11px] font-medium ${
              vrConfig.autoEnvByTime ? "border-cyan-400/55 bg-cyan-500/20 text-white" : "border-white/12 bg-white/5 text-slate-300"
            }`}
          >
            {`Tự đổi cảnh quan theo giờ thực: ${vrConfig.autoEnvByTime ? "Bật" : "Tắt"}`}
          </button>
        </div>
      )}
    </div>
  );

  const displayUserName = userPrefs.displayName.trim() || me.email?.split("@")[0] || "Bạn";

  return (
    <div
      ref={viewportRef}
      className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-[#070b14]"
      style={{ ["--vr-accent" as string]: vrConfig.accentColor }}
      onPointerMove={handleStagePointerMove}
      onPointerLeave={handleStagePointerLeave}
      data-testid="vr-desk-viewport"
    >
      {/* Hidden JSON profile importer */}
      <input
        ref={importInputRef}
        type="file"
        accept="application/json,.json"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0] ?? null;
          void handleImportProfileFile(f);
          e.target.value = "";
        }}
      />

      {/* Dedicated Three.js WebGL physical desk backdrop */}
      <div
        ref={mountRef}
        className={deskViewMode === "os" ? "pointer-events-none absolute inset-0 opacity-0" : "absolute inset-0"}
      />

      {/* Subtle optical VR headset lens visor vignette (no backdrop-filter) */}
      {deskViewMode === "vr3d" && vrConfig.showVisor && (
        <div className="vr-desk-visor pointer-events-none absolute inset-0 z-10" />
      )}

      {/* Floating Spatial Toast Notification */}
      {toast && (
        <div
          role="status"
          className="fixed left-1/2 top-14 z-50 flex -translate-x-1/2 items-center gap-2.5 rounded-xl border border-cyan-400/40 bg-[#0a1224]/95 px-3.5 py-2 text-xs text-slate-100 shadow-2xl"
          data-testid="vr-toast"
        >
          <span>{toast.text}</span>
          {toast.actionLabel && toast.onAction && (
            <button
              type="button"
              onClick={() => {
                toast.onAction?.();
                setToast(null);
              }}
              className="rounded-md border border-cyan-400/50 bg-cyan-500/20 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-cyan-500/30"
            >
              {toast.actionLabel}
            </button>
          )}
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Đóng thông báo"
            className="text-slate-400 hover:text-white"
          >
            ×
          </button>
        </div>
      )}

      {/* Gentle Break Reminder Banner */}
      {breakAlertDue && (
        <div
          role="status"
          className="fixed right-4 top-20 z-50 flex items-center gap-2.5 rounded-xl border border-amber-400/35 bg-[#0e1526]/95 px-3.5 py-2 text-xs text-slate-100 shadow-2xl"
          data-testid="vr-break-banner"
        >
          <span>{`Bạn đã làm việc liên tục ${userPrefs.breakIntervalMin} phút. Nghỉ ngắn giãn mắt nhé!`}</span>
          <button
            type="button"
            onClick={() => {
              setBreakAlertDue(false);
              setTimerDurationMin(5);
              setTimerSeconds(5 * 60);
              setTimerRunning(true);
            }}
            className="rounded-md border border-amber-400/45 bg-amber-500/20 px-2 py-0.5 text-[11px] font-medium text-amber-50 hover:bg-amber-500/30"
          >
            Nghỉ 5p
          </button>
          <button
            type="button"
            onClick={() => setBreakAlertDue(false)}
            className="text-slate-400 hover:text-white"
          >
            Sau
          </button>
        </div>
      )}

      {deskViewMode === "os" ? (
        <VRDeskOSWorkspace
          userKey={me.email}
          displayUserName={displayUserName}
          orgId={orgId}
          clockText={clockText}
          bots={bots}
          gates={gates}
          companyTasks={companyTasks}
          sentGateIds={sentGateIds}
          gateDeliveries={gateDeliveries}
          sessionToBotId={sessionToBotId}
          onResolveGate={handleResolveGateInline}
          onOpenTicket={onOpenTicket}
          todos={todos}
          onAddTodo={handleAddTodo}
          onToggleTodo={handleToggleTodo}
          onDeleteTodo={handleDeleteTodo}
          onClearDoneTodos={handleClearDoneTodos}
          notes={notes}
          onChangeNotes={handleChangeNotes}
          timerSeconds={timerSeconds}
          timerRunning={timerRunning}
          timerDurationMin={timerDurationMin}
          onSelectTimerDuration={(min) => {
            setTimerDurationMin(min);
            setTimerSeconds(min * 60);
            setTimerRunning(false);
          }}
          onToggleTimer={() => setTimerRunning((v) => !v)}
          onResetTimer={() => {
            setTimerRunning(false);
            setTimerSeconds(timerDurationMin * 60);
          }}
          customWidgetCount={customWidgetDefs.length}
          onOpenWidgetGallery={() => setWidgetGalleryOpen(true)}
          onOpenBulkLauncher={() => setBulkLauncherOpen(true)}
          onOpenBriefing={() => setBriefingOpen(true)}
          onOpenPalette={() => setPaletteOpen(true)}
          onOpenDeskSettings={onOpenDeskSettings}
          onSwitchToVR3D={() => switchDeskViewMode("vr3d")}
          onSwitchTo2D={onSwitchTo2D}
          onNotify={(msg) => showToast(msg)}
        />
      ) : (
        <>
          {/* Top peripheral gaze strip */}
          {vrConfig.showTopHud ? (
        <header className="relative z-30 flex h-11 shrink-0 items-center justify-between gap-2 px-4 pt-1">
          <div className="flex min-w-0 items-center gap-2">
            {vrConfig.showClock && (
              <span className="font-mono text-[12px] font-semibold tabular-nums text-sky-200">{clockText}</span>
            )}
            <span className="whitespace-nowrap text-[12.5px] font-semibold tracking-tight text-slate-100">
              {`Bàn VR · ${displayUserName}`}
            </span>
            {timerRunning && (
              <button
                type="button"
                onClick={() => {
                  setWorkMode(true);
                  setRightOpen(true);
                  setRightTab("tools");
                }}
                className="rounded-md border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 font-mono text-[10.5px] font-semibold tabular-nums text-sky-100"
              >
                {`Tập trung ${formatCountdown(timerSeconds)}`}
              </button>
            )}
          </div>

          {workMode && (
            <div className="hidden items-center gap-1 overflow-x-auto md:flex">
              {leftAvailable && (
                <button
                  type="button"
                  onClick={() => {
                    if (focusWin === "left") setFocusWin("none");
                    setLeftOpen((v) => !v);
                  }}
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors ${
                    showLeftFull
                      ? "border-sky-400/45 bg-sky-500/18 text-white"
                      : "border-slate-200/12 bg-[#0a0f1c]/88 text-slate-300 hover:bg-white/10"
                  }`}
                >
                  {inboxBadge > 0 ? `Ưu tiên (${inboxBadge})` : "Ưu tiên"}
                </button>
              )}
              {centerAvailable && (
                <button
                  type="button"
                  onClick={() => {
                    if (focusWin === "center") setFocusWin("none");
                    setCenterOpen((v) => !v);
                  }}
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors ${
                    showCenterFull
                      ? "border-sky-400/45 bg-sky-500/18 text-white"
                      : "border-slate-200/12 bg-[#0a0f1c]/88 text-slate-300 hover:bg-white/10"
                  }`}
                >
                  Giữa
                </button>
              )}
              {rightAvailable && (
                <button
                  type="button"
                  onClick={() => {
                    if (focusWin === "right") setFocusWin("none");
                    setRightOpen((v) => !v);
                  }}
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors ${
                    showRightFull
                      ? "border-sky-400/45 bg-sky-500/18 text-white"
                      : "border-slate-200/12 bg-[#0a0f1c]/88 text-slate-300 hover:bg-white/10"
                  }`}
                >
                  Phải
                </button>
              )}
              <button
                type="button"
                onClick={toggleAllWindows}
                className="whitespace-nowrap shrink-0 rounded-lg border border-slate-200/12 bg-[#0a0f1c]/88 px-2 py-1 text-[11px] font-medium text-slate-300 hover:bg-white/10 hover:text-white"
              >
                {allCollapsed ? "Mở đủ" : "Thu gọn"}
              </button>
              <button
                type="button"
                aria-pressed={vrConfig.freeLayout}
                onClick={() => {
                  updateConfig({ freeLayout: !vrConfig.freeLayout });
                  setFocusWin("none");
                }}
                title="Bật / tắt kéo thả, đổi cỡ và bắt lưới tự do (L)"
                className={`whitespace-nowrap shrink-0 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors ${
                  vrConfig.freeLayout
                    ? "border-sky-400/50 bg-sky-500/20 text-sky-50"
                    : "border-slate-200/12 bg-[#0a0f1c]/88 text-slate-300 hover:bg-white/10"
                }`}
                data-testid="vr-toggle-free-layout"
              >
                {vrConfig.freeLayout ? "Tự do: Bật" : "Tự do"}
              </button>
            </div>
          )}

          <div className="flex shrink-0 items-center gap-1.5">
            {!workMode && hoverLabel && (
              <div className="pointer-events-none hidden rounded-md border border-slate-200/15 bg-[#0a0f1c]/90 px-2.5 py-1 text-[11px] font-medium text-slate-100 sm:block">
                {hoverLabel}
              </div>
            )}
            <button
              type="button"
              aria-pressed={vrConfig.quietMode}
              onClick={() => updateConfig({ quietMode: !vrConfig.quietMode })}
              title="Chế độ im lặng tập trung — ẩn thông báo nổi & chuông (M)"
              className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                vrConfig.quietMode
                  ? "border-amber-400/45 bg-amber-500/18 text-amber-100"
                  : "border-slate-200/14 bg-[#0a0f1c]/90 text-slate-300 hover:border-sky-400/40 hover:text-white"
              }`}
              data-testid="vr-toggle-quiet-mode"
            >
              {vrConfig.quietMode ? "Im lặng" : "Nhắc việc"}
            </button>
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="whitespace-nowrap shrink-0 rounded-lg border border-slate-200/14 bg-[#0a0f1c]/90 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-sky-400/45 hover:text-white"
              data-testid="vr-open-palette"
            >
              Tìm (Ctrl+K)
            </button>
            <button
              type="button"
              onClick={() => {
                setCustomTab("profile");
                setCustomPopoverOpen(true);
              }}
              className="whitespace-nowrap shrink-0 rounded-lg border border-sky-400/40 bg-sky-500/16 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-sky-500/26"
              data-testid="vr-open-display-settings"
            >
              Cá nhân
            </button>
            <button
              type="button"
              onClick={() => switchDeskViewMode("os")}
              className="whitespace-nowrap shrink-0 rounded-lg border border-sky-400/40 bg-sky-500/14 px-2.5 py-1 text-[11px] font-medium text-sky-100 hover:bg-sky-500/24"
              data-testid="vr-switch-to-os"
            >
              Desk OS
            </button>
            <button
              type="button"
              onClick={() => setWorkMode((v) => !v)}
              className="whitespace-nowrap shrink-0 rounded-lg border border-slate-200/14 bg-[#0a0f1c]/90 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-sky-400/45 hover:text-white"
            >
              {workMode ? "Bàn 3D" : "Mở UI"}
            </button>
            <button
              type="button"
              onClick={onSwitchTo2D}
              className="whitespace-nowrap shrink-0 rounded-lg border border-slate-200/14 bg-[#0a0f1c]/90 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-sky-400/45 hover:text-white"
              data-testid="vr-switch-to-2d"
            >
              2D
            </button>
          </div>
        </header>
      ) : (
        <button
          type="button"
          onClick={() => {
            setCustomTab("display");
            setCustomPopoverOpen(true);
          }}
          className="absolute right-3 top-3 z-30 rounded-full border border-slate-200/15 bg-[#0a0f1c]/90 px-3 py-1 text-[11px] font-medium text-slate-100 hover:border-sky-400/50"
        >
          Hiển thị
        </button>
      )}

      {/* Live KPI & SLA Countdown Strip */}
      {workMode && vrConfig.showKpiStrip && (
        <div
          className="relative z-20 flex shrink-0 items-center justify-center gap-1.5 overflow-x-auto px-4 pb-0.5 pt-1 text-[10.5px]"
          data-testid="vr-kpi-strip"
        >
          <button
            type="button"
            onClick={() => {
              setLeftOpen(true);
              setLeftTab("bots");
            }}
            className="whitespace-nowrap shrink-0 rounded-md border border-slate-200/12 bg-[#0a101d]/90 px-2.5 py-1 text-slate-200 hover:border-sky-400/40"
          >
            {`Trực: ${workingCount}/${bots.length} agent`}
          </button>
          <button
            type="button"
            onClick={() => {
              setLeftOpen(true);
              setLeftTab("inbox");
              setInboxFilter("gate");
            }}
            className={`whitespace-nowrap shrink-0 rounded-md border px-2.5 py-1 tabular-nums ${
              oldestGateSla && oldestGateSla.remainingMin !== null && oldestGateSla.remainingMin <= 0
                ? "border-rose-400/40 bg-rose-500/15 text-rose-100"
                : oldestGateSla && oldestGateSla.ageMin >= userPrefs.gateWarnMin
                  ? "border-amber-400/35 bg-amber-500/14 text-amber-100"
                  : "border-slate-200/12 bg-[#0a101d]/90 text-slate-200"
            }`}
          >
            {oldestGateSla
              ? oldestGateSla.remainingMin !== null
                ? oldestGateSla.remainingMin <= 0
                  ? `SLA Gate quá ${formatElapsedCompact(Math.abs(oldestGateSla.remainingMin))}`
                  : `SLA Gate còn ${formatElapsedCompact(oldestGateSla.remainingMin)}`
                : `Gate cũ nhất ${formatElapsedCompact(oldestGateSla.ageMin)}`
              : `Gate chờ: ${gates.length}`}
          </button>
          <button
            type="button"
            onClick={() => {
              setLeftOpen(true);
              setLeftTab("inbox");
              setInboxFilter("urgent");
            }}
            className={`whitespace-nowrap shrink-0 rounded-md border px-2.5 py-1 tabular-nums ${
              urgentCount > 0
                ? "border-rose-400/38 bg-rose-500/14 text-rose-100"
                : "border-slate-200/12 bg-[#0a101d]/90 text-slate-300"
            }`}
          >
            {`Khẩn: ${urgentCount}`}
          </button>
          <button
            type="button"
            onClick={() => {
              setLeftOpen(true);
              setLeftTab("tasks");
              setTaskFilter("active");
            }}
            className="whitespace-nowrap shrink-0 rounded-md border border-slate-200/12 bg-[#0a101d]/90 px-2.5 py-1 tabular-nums text-slate-200 hover:border-sky-400/40"
          >
            {`Task chạy: ${activeTasksCount}`}
          </button>
          <button
            type="button"
            onClick={() => {
              setLeftOpen(true);
              setLeftTab("tasks");
              setTaskFilter("done");
            }}
            className="whitespace-nowrap shrink-0 rounded-md border border-slate-200/12 bg-[#0a101d]/90 px-2.5 py-1 tabular-nums text-slate-200 hover:border-sky-400/40"
          >
            {completionRate !== null ? `Hoàn thành: ${completionRate}%` : `Xong: ${doneTasksCount}`}
          </button>
          <button
            type="button"
            onClick={() => {
              setLeftOpen(true);
              setLeftTab("tickets");
            }}
            className={`whitespace-nowrap shrink-0 rounded-md border px-2.5 py-1 tabular-nums ${
              escalatedTicketsCount > 0
                ? "border-amber-400/35 bg-amber-500/14 text-amber-100"
                : "border-slate-200/12 bg-[#0a101d]/90 text-slate-300"
            }`}
          >
            {`Ticket: ${tickets.length}${escalatedTicketsCount > 0 ? ` (${escalatedTicketsCount} leo thang)` : ""}`}
          </button>
          <button
            type="button"
            onClick={() => setBriefingOpen(true)}
            className="whitespace-nowrap shrink-0 rounded-md border border-sky-400/35 bg-sky-500/12 px-2.5 py-1 font-medium text-sky-100 hover:bg-sky-500/22"
            data-testid="vr-open-briefing"
          >
            Tóm tắt ca
          </button>
        </div>
      )}

      {/* Curved Eye-Level Spatial Cockpit OR Free Drag/Resize Grid Stage */}
      {workMode && !contextLost && (
        <div
          ref={stageRef}
          className={`vr-cockpit-stage relative z-20 flex min-h-0 flex-1 items-stretch justify-center px-3 pb-2 pt-1.5 ${
            draggingActive && vrConfig.snapToGrid ? "vr-snap-grid-overlay" : ""
          }`}
          data-testid="vr-cockpit-stage"
        >
          <div ref={mainGuideLayerRef} className="pointer-events-none absolute inset-0 z-40" />
          <div
            ref={mainHudRef}
            className="vr-snap-hud"
            style={{ opacity: 0, transition: "opacity 110ms ease" }}
          />
          {leftAvailable && !showLeftFull && (
            <button
              type="button"
              onClick={() => {
                setLeftOpen(true);
                if (focusWin !== "none") setFocusWin("none");
              }}
              className="vr-edge-handle absolute left-2 top-1/2 z-30 flex -translate-y-1/2 items-center gap-2 px-2 py-4 text-[11px] font-semibold text-slate-200"
              title="Mở cửa sổ Việc, Bot, Task & Ticket"
            >
              <span>{inboxBadge > 0 ? `Hộp thư (${inboxBadge})` : "Việc · Bot · Ticket"}</span>
            </button>
          )}

          <div
            ref={cockpitRef}
            className={
              isFree
                ? "relative min-h-0 w-full flex-1"
                : isCompactScreen
                  ? "flex min-h-0 w-full items-stretch justify-start gap-3 overflow-x-auto pb-16 pt-1"
                  : "flex min-h-0 w-full max-w-[1520px] items-stretch justify-center gap-3 pb-16 pt-1 transition-transform duration-150 ease-out"
            }
            style={
              isFree || isCompactScreen
                ? undefined
                : { transform: `scale(${vrConfig.uiScale})`, transformStyle: "preserve-3d" }
            }
          >
            {/* ── LEFT WING: Priority Queue, Bots, Tasks, Tickets ── */}
            {showLeftFull && (
              <section
                ref={(node) => {
                  mainWinRefs.current.left = node;
                }}
                onPointerDown={() => {
                  if (isFree) bringWindowToFront("left");
                }}
                className={`vr-spatial-window min-h-0 shrink-0 overflow-hidden ${isFree ? "is-free" : ""} ${focusWin === "left" ? "is-focused" : ""}`}
                style={leftStyle}
                aria-label="Hàng đợi ưu tiên, Bot, Task và Ticket"
                data-testid="vr-win-left"
              >
                <div
                  onPointerDown={(e) => {
                    if ((e.target as HTMLElement).closest("button,select,input")) return;
                    startWindowDragOrResize("left", "drag", e);
                  }}
                  className={`flex h-10 shrink-0 items-center justify-between gap-1 border-b border-slate-200/10 px-2 ${
                    isFree ? "vr-window-drag-handle" : ""
                  }`}
                >
                  <div className="flex items-center gap-0.5 overflow-x-auto">
                    {enabledLeftTabs.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setLeftTab(t.id)}
                        className={`whitespace-nowrap shrink-0 rounded-md px-1.5 py-1 text-[10.5px] font-medium ${
                          activeLeftTab === t.id ? "bg-white/12 text-white" : "text-slate-400 hover:bg-white/6 hover:text-slate-200"
                        }`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex shrink-0 items-center gap-0.5">
                    <button
                      type="button"
                      onClick={() => setFocusWin((f) => (f === "left" ? "none" : "left"))}
                      className="rounded px-1 py-1 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white"
                      aria-label="Phóng to cửa sổ trái"
                    >
                      {focusWin === "left" ? "↙" : "⤢"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setLeftOpen(false);
                        if (focusWin === "left") setFocusWin("none");
                      }}
                      className="rounded px-1.5 py-1 text-[12px] text-slate-300 hover:bg-white/10 hover:text-white"
                      aria-label="Thu gọn cửa sổ trái"
                    >
                      −
                    </button>
                  </div>
                </div>

                {/* Inline filter input for Bots, Tasks & Tickets */}
                {activeLeftTab !== "inbox" && (
                  <div className="flex flex-col gap-1.5 border-b border-white/8 px-2.5 py-1.5">
                    <input
                      value={leftFilter}
                      onChange={(e) => setLeftFilter(e.target.value)}
                      placeholder="Lọc nhanh..."
                      className="w-full rounded-md border border-white/10 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/60"
                    />
                    {activeLeftTab === "tasks" && (
                      <div className="flex flex-wrap gap-1">
                        {(
                          [
                            { id: "all", label: "Tất cả" },
                            { id: "active", label: "Chạy" },
                            { id: "queued", label: "Chờ" },
                            { id: "failed", label: "Lỗi" },
                            { id: "done", label: "Xong" },
                          ] as const
                        ).map((f) => (
                          <button
                            key={f.id}
                            type="button"
                            onClick={() => setTaskFilter(f.id)}
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              taskFilter === f.id ? "bg-cyan-500/25 text-white" : "bg-white/[0.04] text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            {f.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <div className="min-h-0 flex-1 overflow-y-auto p-2.5">
                  {activeLeftTab === "inbox" && (
                    <div className="flex flex-col gap-2">
                      <div className="flex flex-wrap items-center gap-1 pb-0.5">
                        {(
                          [
                            { id: "all", label: `Tất cả (${priorityQueue.length})` },
                            { id: "urgent", label: `Khẩn (${urgentCount})` },
                            { id: "gate", label: `Gate (${gates.length})` },
                            { id: "issue", label: "Sự cố" },
                          ] as const
                        ).map((f) => (
                          <button
                            key={f.id}
                            type="button"
                            onClick={() => setInboxFilter(f.id)}
                            className={`rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${
                              inboxFilter === f.id
                                ? "border-sky-400/45 bg-sky-500/20 text-white"
                                : "border-slate-200/10 bg-white/[0.03] text-slate-400 hover:text-slate-200"
                            }`}
                          >
                            {f.label}
                          </button>
                        ))}
                      </div>

                      {filteredPriorityQueue.length === 0 ? (
                        <div className="rounded-xl border border-slate-200/10 bg-white/[0.025] p-4 text-center text-xs text-slate-400">
                          {priorityQueue.length === 0
                            ? "Hệ thống ổn định — hàng đợi ưu tiên trống."
                            : "Không có mục khớp bộ lọc hiện tại."}
                        </div>
                      ) : (
                        filteredPriorityQueue.map((item) => {
                          const meta = severityMeta(item.severity);
                          return (
                            <div
                              key={item.id}
                              className={`flex flex-col gap-1.5 rounded-xl border p-2.5 text-xs ${meta.border} ${meta.bg}`}
                            >
                              <div className="flex items-center justify-between gap-1.5">
                                <span className={`rounded border px-1.5 py-0.5 text-[9.5px] font-semibold ${meta.badge}`}>
                                  {meta.label}
                                </span>
                                <span className="truncate font-mono text-[10px] tabular-nums text-slate-300/80">
                                  {item.slaRemainingMin !== null
                                    ? item.slaRemainingMin <= 0
                                      ? `Quá SLA ${formatElapsedCompact(Math.abs(item.slaRemainingMin))}`
                                      : `SLA còn ${formatElapsedCompact(item.slaRemainingMin)}`
                                    : item.ageMin !== null
                                      ? `Chờ ${formatElapsedCompact(item.ageMin)}`
                                      : item.kind}
                                </span>
                              </div>
                              <div className="font-medium leading-snug text-slate-100">{item.title}</div>
                              {item.subtitle && <div className="line-clamp-2 text-[10.5px] text-slate-300/80">{item.subtitle}</div>}

                              {item.kind === "gate" && item.gate && (
                                <div className="flex items-center gap-1.5 pt-0.5">
                                  <button
                                    type="button"
                                    disabled={resolvingGateId === item.gate.gateId}
                                    onClick={() => void handleResolveGateInline(item.gate!, "approve")}
                                    className="rounded-md border border-emerald-400/40 bg-emerald-500/20 px-2.5 py-1 text-[10.5px] font-medium text-emerald-100 hover:bg-emerald-500/30 disabled:opacity-50"
                                  >
                                    Duyệt
                                  </button>
                                  <button
                                    type="button"
                                    disabled={resolvingGateId === item.gate.gateId}
                                    onClick={() => void handleResolveGateInline(item.gate!, "reject")}
                                    className="rounded-md border border-rose-400/35 bg-rose-500/15 px-2.5 py-1 text-[10.5px] font-medium text-rose-100 hover:bg-rose-500/25 disabled:opacity-50"
                                  >
                                    Từ chối
                                  </button>
                                </div>
                              )}

                              {item.kind === "failed_task" && item.task && (() => {
                                const tk = item.task!;
                                const mappedBot = tk.botId ? (sessionToBotId.get(tk.botId) ?? tk.botId) : null;
                                return (
                                  <div className="flex flex-wrap items-center gap-1 pt-0.5">
                                    {mappedBot && botMap.has(mappedBot) && (
                                      <button
                                        type="button"
                                        onClick={() =>
                                          openBotInSlot(
                                            mappedBot,
                                            "center",
                                            `Hãy kiểm tra lỗi sau và đề xuất cách sửa: ${tk.lastFailure || tk.title}`,
                                          )
                                        }
                                        className="rounded border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 text-[10.5px] text-sky-100 hover:bg-sky-500/28"
                                      >
                                        Hỏi bot
                                      </button>
                                    )}
                                    {onTaskAction && (
                                      <>
                                        <button
                                          type="button"
                                          disabled={busyTaskId === tk.taskId}
                                          onClick={() => void onTaskAction("retry", tk)}
                                          className="rounded border border-slate-200/18 bg-white/8 px-2 py-0.5 text-[10.5px] text-slate-100 hover:bg-white/15"
                                        >
                                          Thử lại
                                        </button>
                                        <button
                                          type="button"
                                          disabled={busyTaskId === tk.taskId}
                                          onClick={() => void onTaskAction("cancel", tk)}
                                          className="rounded border border-slate-200/12 px-2 py-0.5 text-[10.5px] text-slate-300 hover:bg-rose-500/20"
                                        >
                                          Huỷ
                                        </button>
                                      </>
                                    )}
                                  </div>
                                );
                              })()}

                              {item.kind === "blocked_bot" && item.bot && (
                                <div className="flex items-center gap-1 pt-0.5">
                                  <button
                                    type="button"
                                    onClick={() => openBotInSlot(item.bot!.id, "center")}
                                    className="rounded border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 text-[10.5px] text-sky-100 hover:bg-sky-500/28"
                                  >
                                    Mở agent
                                  </button>
                                </div>
                              )}

                              {item.kind === "urgent_ticket" && item.ticket && (
                                <div className="flex items-center gap-1 pt-0.5">
                                  <button
                                    type="button"
                                    onClick={() => onOpenTicket(item.ticket!.id)}
                                    className="rounded border border-amber-400/40 bg-amber-500/18 px-2 py-0.5 text-[10.5px] text-amber-100 hover:bg-amber-500/28"
                                  >
                                    Xử lý ticket
                                  </button>
                                </div>
                              )}
                            </div>
                          );
                        })
                      )}
                      <button
                        type="button"
                        onClick={onOpenSelfHeal}
                        className="mt-1 w-full rounded-lg border border-slate-200/12 bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-medium text-slate-200 hover:bg-white/10"
                      >
                        Mở Self-Heal watchdog
                      </button>
                    </div>
                  )}

                  {activeLeftTab === "bots" && (
                    <div className="flex flex-col gap-1.5">
                      {filteredBots.length === 0 ? (
                        <div className="rounded-xl border border-white/8 bg-white/[0.03] p-4 text-center text-xs text-slate-400">
                          Không có agent phù hợp.
                        </div>
                      ) : (
                        filteredBots.map((b) => {
                          const pinned = pinnedSet.has(b.id);
                          return (
                            <div key={b.id} className="flex flex-col gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] p-2.5 text-xs">
                              <div className="flex items-center justify-between gap-2">
                                <div className="flex min-w-0 items-center gap-2">
                                  <span className={`h-2 w-2 shrink-0 rounded-full ${statusColorClass(b.status)}`} />
                                  <span className="truncate font-medium text-slate-100">{b.name}</span>
                                </div>
                                {onTogglePinBot && (
                                  <button
                                    type="button"
                                    onClick={() => onTogglePinBot(b.id)}
                                    className={`text-[10.5px] ${pinned ? "text-amber-300" : "text-slate-500 hover:text-slate-200"}`}
                                  >
                                    {pinned ? "★" : "☆"}
                                  </button>
                                )}
                              </div>
                              <div className="truncate text-[10.5px] text-slate-400">
                                {`${statusViLabel(b.status)} · ${b.kind}${b.repo ? ` · ${b.repo}` : ""}`}
                              </div>
                              <div className="flex items-center gap-1 pt-0.5">
                                <button
                                  type="button"
                                  onClick={() => openBotInSlot(b.id, "center")}
                                  className="rounded border border-cyan-400/40 bg-cyan-500/18 px-2 py-0.5 text-[10.5px] font-medium text-cyan-100 hover:bg-cyan-500/28"
                                >
                                  Giữa
                                </button>
                                <button
                                  type="button"
                                  onClick={() => openBotInSlot(b.id, "right")}
                                  className="rounded border border-white/14 bg-white/5 px-2 py-0.5 text-[10.5px] text-slate-200 hover:bg-white/12"
                                >
                                  Phải
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleSpawnScreen("bot", b.id)}
                                  className="rounded border border-sky-400/35 bg-sky-500/14 px-2 py-0.5 text-[10.5px] text-sky-100 hover:bg-sky-500/24"
                                  title="Tách agent này ra một màn hình nổi độc lập"
                                >
                                  Màn rời
                                </button>
                                <button
                                  type="button"
                                  onClick={() => onJump3D(b.id)}
                                  className="ml-auto rounded border border-white/10 px-1.5 py-0.5 text-[10px] text-slate-400 hover:text-white"
                                >
                                  3D
                                </button>
                                <button
                                  type="button"
                                  onClick={() => onJumpMap(b.id)}
                                  className="rounded border border-white/10 px-1.5 py-0.5 text-[10px] text-slate-400 hover:text-white"
                                >
                                  Map
                                </button>
                              </div>
                            </div>
                          );
                        })
                      )}
                    </div>
                  )}

                  {activeLeftTab === "tasks" && (
                    <div className="flex flex-col gap-1.5">
                      {filteredTasks.length === 0 ? (
                        <div className="rounded-xl border border-white/8 bg-white/[0.03] p-4 text-center text-xs text-slate-400">
                          Không có task khớp bộ lọc.
                        </div>
                      ) : (
                        filteredTasks.slice(0, 30).map((tk) => {
                          const bucket = normalizeDeskTaskBucket(tk.status);
                          return (
                            <div key={tk.taskId} className="flex flex-col gap-1 rounded-xl border border-white/10 bg-white/[0.04] p-2.5 text-xs">
                              <div className="font-medium leading-snug text-slate-100">{tk.title || tk.taskId}</div>
                              <div className="flex items-center justify-between text-[10.5px] text-slate-400">
                                <span>{statusViLabel(bucket)}</span>
                                {tk.botName && <span className="truncate">{tk.botName}</span>}
                              </div>
                              {onTaskAction && (bucket === "failed" || bucket === "queued") && (
                                <div className="flex items-center gap-1 pt-0.5">
                                  {bucket === "failed" && (
                                    <button
                                      type="button"
                                      disabled={busyTaskId === tk.taskId}
                                      onClick={() => void onTaskAction("retry", tk)}
                                      className="rounded border border-white/16 bg-white/8 px-2 py-0.5 text-[10.5px] text-slate-100 hover:bg-white/15"
                                    >
                                      Thử lại
                                    </button>
                                  )}
                                  {bucket === "queued" && (
                                    <button
                                      type="button"
                                      disabled={busyTaskId === tk.taskId}
                                      onClick={() => void onTaskAction("force", tk)}
                                      className="rounded border border-cyan-400/35 bg-cyan-500/15 px-2 py-0.5 text-[10.5px] text-cyan-100 hover:bg-cyan-500/25"
                                    >
                                      Chạy ngay
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    disabled={busyTaskId === tk.taskId}
                                    onClick={() => void onTaskAction("cancel", tk)}
                                    className="rounded border border-white/10 px-2 py-0.5 text-[10.5px] text-slate-300 hover:bg-rose-500/20"
                                  >
                                    Huỷ
                                  </button>
                                </div>
                              )}
                            </div>
                          );
                        })
                      )}
                    </div>
                  )}

                  {activeLeftTab === "tickets" && (
                    <div className="flex flex-col gap-1.5">
                      {filteredTickets.length === 0 ? (
                        <div className="rounded-xl border border-white/8 bg-white/[0.03] p-4 text-center text-xs text-slate-400">
                          Chưa có ticket nào.
                        </div>
                      ) : (
                        filteredTickets.slice(0, 30).map((row) => {
                          const mappedBot = row.botId ? (sessionToBotId.get(row.botId) ?? row.botId) : null;
                          return (
                            <div key={row.id} className="flex flex-col gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] p-2.5 text-xs">
                              <div className="font-medium leading-snug text-slate-100">{row.title || row.id}</div>
                              <div className="flex items-center justify-between text-[10.5px] text-slate-400">
                                <span>{row.status}</span>
                                {row.botName && <span className="truncate">{row.botName}</span>}
                              </div>
                              <div className="flex items-center gap-1 pt-0.5">
                                <button
                                  type="button"
                                  onClick={() => onOpenTicket(row.id)}
                                  className="rounded border border-cyan-400/35 bg-cyan-500/15 px-2 py-0.5 text-[10.5px] text-cyan-100 hover:bg-cyan-500/25"
                                >
                                  Mở Board
                                </button>
                                {mappedBot && botMap.has(mappedBot) && (
                                  <button
                                    type="button"
                                    onClick={() => openBotInSlot(mappedBot, "center")}
                                    className="rounded border border-white/14 bg-white/5 px-2 py-0.5 text-[10.5px] text-slate-200 hover:bg-white/12"
                                  >
                                    Mở Bot
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })
                      )}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setLeftOpen(false);
                    if (focusWin === "left") setFocusWin("none");
                  }}
                  aria-label="Thu gọn cửa sổ trái"
                  className="vr-grab-trigger flex h-5 w-full shrink-0 items-center justify-center border-t border-white/6 hover:bg-white/[0.03]"
                >
                  <span className="vr-grab-bar" />
                </button>
                {isFree && (
                  <>
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("left", "resize", e, "e")} className="vr-resize-e" title="Kéo cạnh phải" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("left", "resize", e, "w")} className="vr-resize-w" title="Kéo cạnh trái" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("left", "resize", e, "s")} className="vr-resize-s" title="Kéo cạnh dưới" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("left", "resize", e, "sw")} className="vr-resize-sw" title="Kéo góc trái dưới" />
                    <div
                      role="presentation"
                      onPointerDown={(e) => startWindowDragOrResize("left", "resize", e, "se")}
                      className="vr-resize-handle"
                      title="Kéo để đổi cỡ cửa sổ (giữ Alt để tự do)"
                    />
                  </>
                )}
              </section>
            )}

            {/* ── CENTER PRIMARY WINDOW: Live Session + Editable Quick Prompt Macros ── */}
            {showCenterFull && (
              <section
                ref={(node) => {
                  mainWinRefs.current.center = node;
                }}
                onPointerDown={() => {
                  if (isFree) bringWindowToFront("center");
                }}
                className={`vr-spatial-window min-h-0 overflow-hidden ${isFree ? "is-free" : ""} ${focusWin === "none" || focusWin === "center" ? "is-focused" : ""}`}
                style={centerStyle}
                aria-label="Màn hình làm việc chính"
                data-testid="vr-win-center"
              >
                <div
                  onPointerDown={(e) => {
                    if ((e.target as HTMLElement).closest("button,select,input")) return;
                    startWindowDragOrResize("center", "drag", e);
                  }}
                  className={`flex h-10 shrink-0 items-center justify-between gap-2 border-b border-slate-200/10 px-3 ${
                    isFree ? "vr-window-drag-handle" : ""
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span className={`h-2 w-2 shrink-0 rounded-full ${statusColorClass(centerBot?.status ?? "idle")}`} />
                    {bots.length > 0 ? (
                      <select
                        value={centerBot?.id ?? ""}
                        onChange={(e) => {
                          if (e.target.value) openBotInSlot(e.target.value, "center");
                        }}
                        aria-label="Chọn agent cho màn hình chính"
                        className="max-w-[200px] truncate rounded-md border border-white/10 bg-[#0d1527] px-2 py-0.5 text-[11.5px] font-semibold text-slate-100 outline-none focus:border-cyan-400/60"
                      >
                        {bots.map((b) => (
                          <option key={b.id} value={b.id}>
                            {`${b.name} (${statusViLabel(b.status)})`}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <span className="text-[12px] font-semibold text-slate-100">Màn hình chính</span>
                    )}
                    {centerBot?.repo && <span className="hidden truncate text-[10.5px] text-slate-400 lg:inline">{centerBot.repo}</span>}
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {rightBot && centerBot && rightBot.id !== centerBot.id && (
                      <button
                        type="button"
                        onClick={swapCenterAndRight}
                        title="Đổi vị trí với màn hình phụ"
                        className="rounded px-1.5 py-1 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white"
                      >
                        ⇄
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setFocusWin((f) => (f === "center" ? "none" : "center"))}
                      className="rounded px-1.5 py-1 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white"
                      aria-label="Phóng to màn hình chính"
                    >
                      {focusWin === "center" ? "↙" : "⤢"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setCenterOpen(false);
                        if (focusWin === "center") setFocusWin("none");
                      }}
                      className="rounded px-1.5 py-1 text-[12px] text-slate-300 hover:bg-white/10 hover:text-white"
                      aria-label="Thu gọn màn hình chính"
                    >
                      −
                    </button>
                  </div>
                </div>

                {/* Toggleable Editable Quick Prompt Macros bar (with variable expansion!) */}
                {centerBot && vrConfig.showQuickPrompts && (
                  <div className="flex shrink-0 items-center gap-1 overflow-x-auto border-b border-slate-200/8 px-2.5 py-1.5">
                    {quickPrompts.map((qp) => (
                      <button
                        key={qp.id}
                        type="button"
                        onClick={() => {
                          const expanded = expandQuickPrompt(qp.prompt, {
                            botName: centerBot.name,
                            taskTitle: centerBot.activeTask?.title,
                            userName: displayUserName,
                          });
                          setCenterPrefill((prev) => ({ text: expanded, version: prev.version + 1 }));
                        }}
                        className="whitespace-nowrap shrink-0 rounded-md border border-slate-200/10 bg-white/[0.04] px-2 py-0.5 text-[10.5px] font-medium text-slate-200 hover:border-sky-400/45 hover:bg-sky-500/18 hover:text-white"
                        title={qp.prompt}
                      >
                        {qp.label}
                      </button>
                    ))}
                    <button
                      type="button"
                      onClick={() => setPromptLibraryOpen(true)}
                      title="Quản lý & chỉnh sửa thư viện lệnh mẫu cá nhân"
                      className="ml-auto whitespace-nowrap shrink-0 rounded-md border border-slate-200/12 bg-white/[0.03] px-2 py-0.5 text-[10.5px] font-medium text-sky-200 hover:border-sky-400/45 hover:bg-sky-500/16"
                      data-testid="vr-edit-prompts-btn"
                    >
                      Sửa mẫu
                    </button>
                  </div>
                )}

                <div className="min-h-0 flex-1 overflow-hidden">
                  {centerBot ? (
                    <SessionPanel
                      bot={centerBot}
                      panelMode
                      activeSessionIdOverride={centerPanelItem?.sessionId ?? null}
                      onActiveSessionChange={(sid) => {
                        if (!centerPanelItem) return;
                        onChangeDeskState((prev) => ({
                          ...prev,
                          panels: prev.panels.map((p) =>
                            p.panelId === centerPanelItem.panelId ? { ...p, sessionId: sid } : p,
                          ),
                        }));
                      }}
                      paused={centerPanelItem?.paused ?? false}
                      refreshTrigger={refreshTick}
                      externalDraft={centerPanelItem?.draftText ?? ""}
                      onExternalDraftChange={(text) => {
                        if (!centerPanelItem) return;
                        onChangeDeskState((prev) => ({
                          ...prev,
                          panels: prev.panels.map((p) =>
                            p.panelId === centerPanelItem.panelId ? { ...p, draftText: text } : p,
                          ),
                        }));
                      }}
                      prefillText={centerPrefill.text}
                      prefillVersion={centerPrefill.version}
                      onClose={() => {
                        setCenterOpen(false);
                        if (focusWin === "center") setFocusWin("none");
                      }}
                      orgId={orgId}
                      gates={gates.filter(
                        (g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === centerBot.id,
                      )}
                      unassignedGates={gates.filter((g) => !g.botId)}
                      sentGateIds={sentGateIds}
                      gateDeliveries={gateDeliveries}
                      onResolveGate={onResolveGate}
                      initialFocusTaskId={centerPanelItem?.focusTaskId}
                      onOpenTicket={onOpenTicket}
                    />
                  ) : (
                    <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
                      <h2 className="text-sm font-semibold text-slate-100">
                        Chưa có agent nào đang mở trên bàn làm việc
                      </h2>
                      <p className="max-w-md text-xs leading-relaxed text-slate-300/85">
                        Bạn vẫn có thể dùng đầy đủ Việc hôm nay, Ghi chú, Hẹn giờ tập trung, Tìm nhanh (Ctrl+K) và tùy chỉnh bàn 3D ngay tại đây. Khi có agent kết nối, khung chat/terminal trực tiếp sẽ nổi ngay chính giữa.
                      </p>
                      <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                        <button
                          type="button"
                          onClick={() => {
                            setRightOpen(true);
                            setRightTab("tools");
                          }}
                          className="rounded-lg border border-cyan-400/50 bg-cyan-500/20 px-3 py-1.5 text-xs font-medium text-white hover:bg-cyan-500/30"
                        >
                          Mở Tiện ích
                        </button>
                        <button
                          type="button"
                          onClick={() => setWorkMode(false)}
                          className="rounded-lg border border-white/15 bg-white/6 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/12"
                        >
                          Ngắm bàn 3D
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setCenterOpen(false);
                    if (focusWin === "center") setFocusWin("none");
                  }}
                  aria-label="Thu gọn màn hình chính"
                  className="vr-grab-trigger flex h-5 w-full shrink-0 items-center justify-center border-t border-white/6 hover:bg-white/[0.03]"
                >
                  <span className="vr-grab-bar" />
                </button>
                {isFree && (
                  <>
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("center", "resize", e, "e")} className="vr-resize-e" title="Kéo cạnh phải" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("center", "resize", e, "w")} className="vr-resize-w" title="Kéo cạnh trái" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("center", "resize", e, "s")} className="vr-resize-s" title="Kéo cạnh dưới" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("center", "resize", e, "sw")} className="vr-resize-sw" title="Kéo góc trái dưới" />
                    <div
                      role="presentation"
                      onPointerDown={(e) => startWindowDragOrResize("center", "resize", e, "se")}
                      className="vr-resize-handle"
                      title="Kéo để đổi cỡ cửa sổ (giữ Alt để tự do)"
                    />
                  </>
                )}
              </section>
            )}

            {/* ── RIGHT WING: Session 2, Dispatch, Tools, Customize ── */}
            {showRightFull && (
              <section
                ref={(node) => {
                  mainWinRefs.current.right = node;
                }}
                onPointerDown={() => {
                  if (isFree) bringWindowToFront("right");
                }}
                className={`vr-spatial-window min-h-0 shrink-0 overflow-hidden ${isFree ? "is-free" : ""} ${focusWin === "right" ? "is-focused" : ""}`}
                style={rightStyle}
                aria-label="Màn hình phụ, giao việc và tiện ích"
                data-testid="vr-win-right"
              >
                <div
                  onPointerDown={(e) => {
                    if ((e.target as HTMLElement).closest("button,select,input")) return;
                    startWindowDragOrResize("right", "drag", e);
                  }}
                  className={`flex h-10 shrink-0 items-center justify-between gap-1 border-b border-slate-200/10 px-2 ${
                    isFree ? "vr-window-drag-handle" : ""
                  }`}
                >
                  <div className="flex items-center gap-0.5 overflow-x-auto">
                    {enabledRightTabs.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setRightTab(t.id)}
                        className={`whitespace-nowrap shrink-0 rounded-md px-1.5 py-1 text-[10.5px] font-medium ${
                          activeRightTab === t.id ? "bg-white/12 text-white" : "text-slate-400 hover:bg-white/6 hover:text-slate-200"
                        }`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                  <div className="flex shrink-0 items-center gap-0.5">
                    <button
                      type="button"
                      onClick={() => setFocusWin((f) => (f === "right" ? "none" : "right"))}
                      className="rounded px-1 py-1 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white"
                      aria-label="Phóng to cửa sổ phải"
                    >
                      {focusWin === "right" ? "↙" : "⤢"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRightOpen(false);
                        if (focusWin === "right") setFocusWin("none");
                      }}
                      className="rounded px-1.5 py-1 text-[12px] text-slate-300 hover:bg-white/10 hover:text-white"
                      aria-label="Thu gọn cửa sổ phải"
                    >
                      −
                    </button>
                  </div>
                </div>

                <div className="min-h-0 flex-1 overflow-hidden">
                  {activeRightTab === "session" && (
                    rightBot ? (
                      <div className="flex h-full min-h-0 flex-col">
                        {bots.length > 1 && (
                          <div className="flex items-center gap-2 border-b border-white/8 px-2.5 py-1.5">
                            <span className={`h-2 w-2 shrink-0 rounded-full ${statusColorClass(rightBot.status)}`} />
                            <select
                              value={rightBot.id}
                              onChange={(e) => openBotInSlot(e.target.value, "right")}
                              className="min-w-0 flex-1 truncate rounded border border-white/10 bg-[#0d1527] px-2 py-0.5 text-[11px] text-slate-100 outline-none focus:border-cyan-400/60"
                            >
                              {bots.map((b) => (
                                <option key={b.id} value={b.id}>
                                  {`${b.name} (${statusViLabel(b.status)})`}
                                </option>
                              ))}
                            </select>
                          </div>
                        )}
                        <div className="min-h-0 flex-1 overflow-hidden">
                          <SessionPanel
                            bot={rightBot}
                            panelMode
                            activeSessionIdOverride={rightPanelItem?.sessionId ?? null}
                            onActiveSessionChange={(sid) => {
                              if (!rightPanelItem) return;
                              onChangeDeskState((prev) => ({
                                ...prev,
                                panels: prev.panels.map((p) =>
                                  p.panelId === rightPanelItem.panelId ? { ...p, sessionId: sid } : p,
                                ),
                              }));
                            }}
                            paused={rightPanelItem?.paused ?? false}
                            refreshTrigger={refreshTick}
                            externalDraft={rightPanelItem?.draftText ?? ""}
                            onExternalDraftChange={(text) => {
                              if (!rightPanelItem) return;
                              onChangeDeskState((prev) => ({
                                ...prev,
                                panels: prev.panels.map((p) =>
                                  p.panelId === rightPanelItem.panelId ? { ...p, draftText: text } : p,
                                ),
                              }));
                            }}
                            onClose={() => setRightTab("dispatch")}
                            orgId={orgId}
                            gates={gates.filter(
                              (g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === rightBot.id,
                            )}
                            unassignedGates={[]}
                            sentGateIds={sentGateIds}
                            gateDeliveries={gateDeliveries}
                            onResolveGate={onResolveGate}
                            initialFocusTaskId={rightPanelItem?.focusTaskId}
                            onOpenTicket={onOpenTicket}
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="flex h-full flex-col items-center justify-center gap-2 p-4 text-center text-xs text-slate-400">
                        <p>Chưa có bot nào để mở song song.</p>
                      </div>
                    )
                  )}

                  {activeRightTab === "dispatch" && (
                    <div className="flex h-full flex-col gap-3 overflow-y-auto p-3">
                      <form onSubmit={handleQuickDispatchSubmit} className="flex flex-col gap-2">
                        <div className="text-[11.5px] font-semibold text-slate-100">Giao việc nhanh</div>
                        {bots.length > 0 && (
                          <select
                            value={effectiveDispatchBotId}
                            onChange={(e) => setDispatchBotId(e.target.value)}
                            className="rounded-lg border border-white/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-400/60"
                          >
                            {bots.map((b) => (
                              <option key={b.id} value={b.id}>
                                {`${b.name} · ${b.kind}`}
                              </option>
                            ))}
                          </select>
                        )}
                        <input
                          value={dispatchTitle}
                          onChange={(e) => setDispatchTitle(e.target.value)}
                          placeholder="Tiêu đề ngắn (tùy chọn)"
                          className="rounded-lg border border-white/12 bg-white/[0.04] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/60"
                        />
                        <textarea
                          rows={4}
                          value={dispatchSpec}
                          onChange={(e) => setDispatchSpec(e.target.value)}
                          placeholder="Mô tả yêu cầu cần agent thực hiện..."
                          className="resize-none rounded-lg border border-white/12 bg-white/[0.04] px-2.5 py-2 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/60"
                        />
                        <button
                          type="submit"
                          disabled={dispatchBusy || !dispatchSpec.trim() || !effectiveDispatchBotId || !onDispatchTask}
                          className="rounded-lg border border-cyan-400/50 bg-cyan-500/22 px-3 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500/32 disabled:opacity-45"
                        >
                          {dispatchBusy ? "Đang giao..." : "Giao task ngay"}
                        </button>
                        {dispatchNote && <p className="text-[11px] text-cyan-200">{dispatchNote}</p>}
                      </form>

                      <div className="border-t border-white/10 pt-2.5">
                        <div className="mb-1.5 text-[11px] font-medium text-slate-400">Chuyển nhanh</div>
                        <div className="grid grid-cols-2 gap-1.5">
                          <button
                            type="button"
                            onClick={() => onJump3D(centerBot?.id ?? bots[0]?.id ?? "")}
                            className="rounded-lg border border-white/12 bg-white/[0.04] px-2 py-1.5 text-[11px] text-slate-200 hover:bg-white/10"
                          >
                            Văn phòng 3D
                          </button>
                          <button
                            type="button"
                            onClick={() => onJumpMap(centerBot?.id ?? bots[0]?.id ?? "")}
                            className="rounded-lg border border-white/12 bg-white/[0.04] px-2 py-1.5 text-[11px] text-slate-200 hover:bg-white/10"
                          >
                            Bản đồ 2D
                          </button>
                        </div>
                      </div>
                    </div>
                  )}

                  {activeRightTab === "tools" && (
                    <VRDeskToolsPanel
                      timerSeconds={timerSeconds}
                      timerRunning={timerRunning}
                      timerDurationMin={timerDurationMin}
                      onSelectDuration={(min) => {
                        setTimerDurationMin(min);
                        setTimerRunning(false);
                        setTimerSeconds(min * 60);
                      }}
                      onToggleTimer={() => setTimerRunning((v) => !v)}
                      onResetTimer={() => {
                        setTimerRunning(false);
                        setTimerSeconds(timerDurationMin * 60);
                      }}
                      focusSound={userPrefs.focusSound}
                      focusVolume={userPrefs.focusVolume}
                      chimeEnabled={userPrefs.chimeEnabled}
                      onChangeFocusSound={handleChangeFocusSound}
                      onChangeFocusVolume={handleChangeFocusVolume}
                      onToggleChime={() => updateUserPrefs({ chimeEnabled: !userPrefs.chimeEnabled })}
                      onTestChime={() => focusAudio.playChime(userPrefs.focusVolume || 0.3)}
                      breakIntervalMin={userPrefs.breakIntervalMin}
                      breakRemainingMin={Math.max(0, userPrefs.breakIntervalMin - workMinutesElapsed)}
                      onChangeBreakInterval={(min) => {
                        updateUserPrefs({ breakIntervalMin: min });
                        setWorkMinutesElapsed(0);
                      }}
                      onStartBreakNow={() => {
                        setBreakAlertDue(false);
                        setWorkMinutesElapsed(0);
                        setTimerDurationMin(5);
                        setTimerSeconds(5 * 60);
                        setTimerRunning(true);
                      }}
                      onOpenPromptLibrary={() => setPromptLibraryOpen(true)}
                      onOpenBriefing={() => setBriefingOpen(true)}
                      todos={todos}
                      onAddTodo={handleAddTodo}
                      onToggleTodo={handleToggleTodo}
                      onDeleteTodo={handleDeleteTodo}
                      onClearDoneTodos={handleClearDoneTodos}
                      notes={notes}
                      onChangeNotes={handleChangeNotes}
                    />
                  )}

                  {activeRightTab === "customize" && (
                    <div className="h-full overflow-y-auto p-3">{renderCustomizeBody()}</div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setRightOpen(false);
                    if (focusWin === "right") setFocusWin("none");
                  }}
                  aria-label="Thu gọn cửa sổ phải"
                  className="vr-grab-trigger flex h-5 w-full shrink-0 items-center justify-center border-t border-white/6 hover:bg-white/[0.03]"
                >
                  <span className="vr-grab-bar" />
                </button>
                {isFree && (
                  <>
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("right", "resize", e, "e")} className="vr-resize-e" title="Kéo cạnh phải" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("right", "resize", e, "w")} className="vr-resize-w" title="Kéo cạnh trái" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("right", "resize", e, "s")} className="vr-resize-s" title="Kéo cạnh dưới" />
                    <div role="presentation" onPointerDown={(e) => startWindowDragOrResize("right", "resize", e, "sw")} className="vr-resize-sw" title="Kéo góc trái dưới" />
                    <div
                      role="presentation"
                      onPointerDown={(e) => startWindowDragOrResize("right", "resize", e, "se")}
                      className="vr-resize-handle"
                      title="Kéo để đổi cỡ cửa sổ (giữ Alt để tự do)"
                    />
                  </>
                )}
              </section>
            )}
          </div>

          {rightAvailable && !showRightFull && (
            <button
              type="button"
              onClick={() => {
                setRightOpen(true);
                if (focusWin !== "none") setFocusWin("none");
              }}
              className="vr-edge-handle absolute right-2 top-1/2 z-30 flex -translate-y-1/2 items-center gap-2 px-2 py-4 text-[11px] font-semibold text-slate-200"
              title="Mở cửa sổ Phụ & Tiện ích"
            >
              <span>Phụ · Tiện ích</span>
            </button>
          )}

          {/* Pluggable Spatial Desk Widgets (Core + Add-ons + Custom User Widgets) */}
          <VRWidgetLayer
            stageRef={stageRef}
            widgets={widgets}
            customDefs={customWidgetDefs}
            activeWorkspace={multiScreen.activeWorkspace}
            userKey={me.email}
            maxFullSlots={maxFullWidgetSlots}
            dockCollapsed={dockCollapsed}
            hideMinimalStrip={!dockCollapsed && (broadcastOpen || customPopoverOpen || spawnMenuOpen)}
            snapEnabled={vrConfig.snapToGrid}
            uiOpacity={vrConfig.uiOpacity}
            otherRects={[
              ...(isFree && showLeftFull ? [windowLayout.left] : []),
              ...(isFree && showCenterFull ? [windowLayout.center] : []),
              ...(isFree && showRightFull ? [windowLayout.right] : []),
              ...getVisibleScreensForWorkspace(multiScreen, multiScreen.activeWorkspace)
                .filter((s) => !s.minimized && !s.maximized)
                .map((s) => ({ x: s.x, y: s.y, width: s.width, height: s.height })),
            ]}
            bots={bots}
            gates={gates}
            companyTasks={companyTasks}
            priorityQueue={priorityQueue}
            clockText={clockText}
            timerSeconds={timerSeconds}
            timerRunning={timerRunning}
            onToggleTimer={() => setTimerRunning((r) => !r)}
            onResetTimer={() => {
              setTimerRunning(false);
              setTimerSeconds(timerDurationMin * 60);
            }}
            todos={todos}
            onAddTodo={handleAddTodo}
            onToggleTodo={handleToggleTodo}
            notes={notes}
            onChangeNotes={handleChangeNotes}
            quickPrompts={quickPrompts}
            onUsePrompt={(template) => {
              const expanded = expandQuickPrompt(template, {
                botName: centerBot?.name,
                taskTitle: centerBot?.activeTask?.title,
                userName: displayUserName,
              });
              setWorkMode(true);
              setCenterOpen(true);
              setCenterPrefill((prev) => ({ text: expanded, version: prev.version + 1 }));
            }}
            focusSound={userPrefs.focusSound}
            focusVolume={userPrefs.focusVolume}
            onChangeSound={handleChangeFocusSound}
            onChangeVolume={handleChangeFocusVolume}
            onOpenBotInCenter={(botId) => openBotInSlot(botId, "center")}
            onResolveGate={handleResolveGateInline}
            onTaskAction={onTaskAction}
            onDispatchTask={onDispatchTask}
            onSpawnActiveBotGrid={handleSpawnActiveBotGrid}
            onStartQuickFocus={handleQuickFocusSweep}
            onOpenFullBulkLauncher={() => setBulkLauncherOpen(true)}
            onAfterBulkAction={(msg) => {
              setRefreshTick((t) => t + 1);
              showToast(msg);
            }}
            onSendJiraPromptToCenter={(prompt, issue) => {
              setWorkMode(true);
              setCenterOpen(true);
              setCenterPrefill((prev) => ({ text: prompt, version: prev.version + 1 }));
              showToast(`Đã mở ${issue.key} trong cửa sổ chính.`);
            }}
            onJiraSyncComplete={(st) => {
              if (st.lastStatus === "ok") {
                setRefreshTick((t) => t + 1);
                showToast(`Đã đồng bộ ${st.issues.length} task Jira qua RAI MCP.`);
              } else if (st.lastDetail) {
                showToast(st.lastDetail);
              }
            }}
            onSendBaDevContextToCenter={(prompt, thread) => {
              setWorkMode(true);
              setCenterOpen(true);
              setCenterPrefill((prev) => ({ text: prompt, version: prev.version + 1 }));
              showToast(`Đã gửi Decision từ ${thread.jiraKey || thread.title} vào cửa sổ AI.`);
            }}
            onChangeWidgets={updateWidgets}
            onChangeCustomDefs={updateCustomWidgetDefs}
            onPromoteWidget={handlePromoteWidget}
            onMinimizeWidget={handleMinimizeWidget}
            onDragStateChange={setDraggingActive}
          />

          {/* Dynamic Multi-Screen Floating Layer */}
          <VRExtraScreenLayer
            stageRef={stageRef}
            state={multiScreen}
            mainWindowRects={
              isFree
                ? [
                    ...(showLeftFull ? [windowLayout.left] : []),
                    ...(showCenterFull ? [windowLayout.center] : []),
                    ...(showRightFull ? [windowLayout.right] : []),
                  ]
                : []
            }
            snapEnabled={vrConfig.snapToGrid}
            uiOpacity={vrConfig.uiOpacity}
            orgId={orgId}
            bots={bots}
            gates={gates}
            companyTasks={companyTasks}
            tickets={tickets}
            priorityQueue={priorityQueue}
            sentGateIds={sentGateIds}
            gateDeliveries={gateDeliveries}
            sessionToBotId={sessionToBotId}
            busyTaskId={busyTaskId}
            notes={notes}
            onChangeNotes={handleChangeNotes}
            timerSeconds={timerSeconds}
            timerRunning={timerRunning}
            onToggleTimer={() => setTimerRunning((r) => !r)}
            todos={todos}
            onToggleTodo={handleToggleTodo}
            onAddTodo={handleAddTodo}
            onChangeState={updateMultiScreen}
            onResolveGate={handleResolveGateInline}
            onTaskAction={onTaskAction}
            onDispatchTask={onDispatchTask}
            onOpenTicket={onOpenTicket}
            onOpenBotInCenter={(botId) => openBotInSlot(botId, "center")}
            onDragStateChange={setDraggingActive}
          />
        </div>
      )}

      {/* WebGL context lost recovery banner */}
      {contextLost && (
        <div className="absolute inset-0 z-40 flex items-center justify-center bg-[#060a14]/92 p-4">
          <div className="flex max-w-sm flex-col items-center gap-3 rounded-xl border border-white/15 bg-[#0c1322] p-5 text-center">
            <h2 className="text-sm font-semibold text-slate-100">Mất kết nối đồ họa 3D</h2>
            <p className="text-xs text-slate-300">
              Trình duyệt tạm ngắt WebGL. Bạn có thể chuyển sang chế độ 2D để tiếp tục làm việc bình thường.
            </p>
            <button
              type="button"
              onClick={onSwitchTo2D}
              className="rounded-lg border border-cyan-400/50 bg-cyan-500/20 px-3 py-1.5 text-xs font-medium text-white hover:bg-cyan-500/30"
            >
              Mở Bàn làm việc 2D
            </button>
          </div>
        </div>
      )}

      {/* Bottom Spatial Ornament Dock + Broadcast + Customizer Popover */}
      <div className="pointer-events-none absolute inset-x-0 bottom-3 z-30 flex flex-col items-center gap-2 px-3">
        {!dockCollapsed && broadcastOpen && (
          <div
            className="pointer-events-auto w-full max-w-[640px] rounded-2xl border border-white/16 p-3 shadow-2xl"
            style={{ background: glassBg(0.95) }}
            data-testid="vr-broadcast-panel"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-100">Gửi lệnh hàng loạt</span>
              <button
                type="button"
                onClick={() => {
                  setBroadcastOpen(false);
                  setBroadcastConfirm(false);
                }}
                className="text-slate-400 hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="mb-2 flex flex-wrap gap-1">
              <button
                type="button"
                onClick={() =>
                  setBroadcastTargets((prev) => (prev.length === bots.length ? [] : bots.map((b) => b.id)))
                }
                className="rounded border border-white/14 bg-white/6 px-2 py-0.5 text-[10.5px] text-slate-200 hover:bg-white/12"
              >
                Chọn tất cả
              </button>
              {bots.map((b) => {
                const checked = broadcastTargets.includes(b.id);
                return (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() =>
                      setBroadcastTargets((prev) =>
                        prev.includes(b.id) ? prev.filter((id) => id !== b.id) : [...prev, b.id],
                      )
                    }
                    className={`rounded border px-2 py-0.5 text-[10.5px] ${
                      checked ? "border-cyan-400/50 bg-cyan-500/20 text-white" : "border-white/10 text-slate-400"
                    }`}
                  >
                    {b.name}
                  </button>
                );
              })}
            </div>
            <form onSubmit={handleBroadcastSubmit} className="flex flex-wrap items-center gap-2">
              <input
                value={broadcastText}
                onChange={(e) => {
                  setBroadcastText(e.target.value);
                  if (broadcastConfirm) setBroadcastConfirm(false);
                }}
                placeholder="Nhập lệnh hoặc câu hỏi gửi đồng thời…"
                className="min-w-[200px] flex-1 rounded-lg border border-white/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/60"
              />
              {broadcastConfirm ? (
                <div className="flex items-center gap-1.5 rounded-lg border border-rose-400/40 bg-rose-500/15 px-2.5 py-1 text-[11px] text-rose-100">
                  <span>Lệnh rủi ro tới terminal!</span>
                  <button type="submit" className="rounded bg-rose-500/35 px-2 py-0.5 font-semibold text-white">
                    Vẫn gửi
                  </button>
                </div>
              ) : (
                <button
                  type="submit"
                  disabled={broadcastBusy || !broadcastText.trim() || broadcastTargets.length === 0}
                  className="rounded-lg border border-cyan-400/50 bg-cyan-500/22 px-3 py-1.5 text-xs font-medium text-white hover:bg-cyan-500/32 disabled:opacity-45"
                >
                  {`Gửi (${broadcastTargets.length})`}
                </button>
              )}
            </form>
          </div>
        )}

        {!dockCollapsed && customPopoverOpen && (
          <div
            className="pointer-events-auto w-full max-w-[540px] rounded-2xl border border-white/15 p-3.5 shadow-2xl"
            style={{ background: glassBg(0.95) }}
            data-testid="vr-custom-panel"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-100">Tùy chỉnh không gian VR</span>
              <button
                type="button"
                onClick={() => setCustomPopoverOpen(false)}
                aria-label="Đóng tùy chỉnh"
                className="rounded px-1.5 py-0.5 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
              >
                ×
              </button>
            </div>
            {renderCustomizeBody()}
          </div>
        )}

        {/* Minimized extra screen restore tray */}
        {!dockCollapsed && workMode && (() => {
          const minimizedScreens = getVisibleScreensForWorkspace(multiScreen, multiScreen.activeWorkspace).filter(
            (s) => s.minimized,
          );
          if (minimizedScreens.length === 0) return null;
          return (
            <div
              className="pointer-events-auto flex max-w-full flex-wrap items-center justify-center gap-1.5"
              data-testid="vr-minimized-tray"
            >
              {minimizedScreens.map((scr) => (
                <button
                  key={scr.id}
                  type="button"
                  onClick={() =>
                    updateMultiScreen((prev) => ({
                      ...prev,
                      screens: prev.screens.map((s) => (s.id === scr.id ? { ...s, minimized: false } : s)),
                    }))
                  }
                  className="flex items-center gap-1.5 rounded-full border border-sky-400/35 bg-[#0b1324]/92 px-3 py-1 text-[11px] font-medium text-sky-100 hover:bg-sky-500/20"
                >
                  <span className="max-w-[140px] truncate">{scr.title}</span>
                  <span className="text-[10px] text-sky-300">↑</span>
                </button>
              ))}
            </div>
          );
        })()}

        {/* + Màn mới Launcher Popover */}
        {!dockCollapsed && spawnMenuOpen && (
          <div
            className="pointer-events-auto w-full max-w-[460px] rounded-2xl border border-white/15 p-3 shadow-2xl"
            style={{ background: glassBg(0.96) }}
            data-testid="vr-spawn-menu"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-100">
                {`Thêm màn nổi vào ${multiScreen.workspaceNames[multiScreen.activeWorkspace] || "Không gian hiện tại"}`}
              </span>
              <button
                type="button"
                onClick={() => setSpawnMenuOpen(false)}
                aria-label="Đóng bảng thêm màn"
                className="rounded px-1.5 py-0.5 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
              >
                ×
              </button>
            </div>
            <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
              {(
                [
                  { kind: "bot", label: "Phiên Agent" },
                  { kind: "inbox", label: "Hàng đợi ưu tiên" },
                  { kind: "tasks", label: "Danh sách Task" },
                  { kind: "tickets", label: "Bảng Ticket" },
                  { kind: "dispatch", label: "Giao việc nhanh" },
                  { kind: "notes", label: "Ghi chú nổi" },
                  { kind: "tools", label: "Tiện ích tập trung" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.kind}
                  type="button"
                  onClick={() => handleSpawnScreen(opt.kind)}
                  className="rounded-lg border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-left text-[11px] font-medium text-slate-100 hover:border-sky-400/45 hover:bg-sky-500/16"
                  data-testid={`vr-spawn-${opt.kind}`}
                >
                  {`+ ${opt.label}`}
                </button>
              ))}
            </div>
          </div>
        )}

        {!vrConfig.showBottomDock || dockCollapsed ? (
          <button
            type="button"
            onClick={() => {
              if (!vrConfig.showBottomDock) updateConfig({ showBottomDock: true });
              setDockCollapsed(false);
            }}
            className="pointer-events-auto whitespace-nowrap shrink-0 rounded-full border border-white/15 bg-[#080d18]/92 px-4 py-1.5 text-[11px] font-medium text-slate-100 hover:border-cyan-400/50"
          >
            Hiện thanh điều khiển (H)
          </button>
        ) : (
          <nav
            className="pointer-events-auto flex max-w-full items-center gap-1 overflow-x-auto rounded-2xl border border-white/14 px-2.5 py-1.5 shadow-2xl"
            style={{ background: glassBg(0.92) }}
            aria-label="Thanh điều khiển bàn làm việc VR"
          >
            {workMode && (
              <>
                <div
                  className="flex shrink-0 items-center gap-0.5 rounded-lg border border-white/10 bg-white/[0.03] p-0.5"
                  role="group"
                  aria-label="Chuyển không gian làm việc ảo"
                >
                  {WORKSPACE_IDS.map((wsId, idx) => {
                    const active = multiScreen.activeWorkspace === wsId;
                    const count = multiScreen.screens.filter((s) => s.workspaceId === wsId).length;
                    return (
                      <button
                        key={wsId}
                        type="button"
                        onClick={() => switchVirtualWorkspace(wsId)}
                        title={`Không gian ${idx + 1}: ${multiScreen.workspaceNames[wsId]} (Alt+Shift+${idx + 1})`}
                        data-testid={`vr-ws-${wsId}`}
                        className={`whitespace-nowrap shrink-0 rounded-md px-2 py-1 text-[10.5px] font-semibold transition-colors ${
                          active
                            ? "bg-sky-500/30 text-white"
                            : "text-slate-400 hover:bg-white/8 hover:text-slate-100"
                        }`}
                      >
                        {count > 0 ? `${idx + 1}·${count}` : `${idx + 1}`}
                      </button>
                    );
                  })}
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSpawnMenuOpen((v) => !v);
                    setCustomPopoverOpen(false);
                    setBroadcastOpen(false);
                  }}
                  data-testid="vr-spawn-toggle"
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                    spawnMenuOpen
                      ? "border-sky-400/55 bg-sky-500/24 text-white"
                      : "border-sky-400/30 bg-sky-500/12 text-sky-100 hover:bg-sky-500/22"
                  }`}
                >
                  + Màn mới
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setWidgetGalleryOpen(true);
                    setSpawnMenuOpen(false);
                    setCustomPopoverOpen(false);
                    setBroadcastOpen(false);
                  }}
                  data-testid="vr-open-widgets"
                  title="Gắn / quản lý Widget Core & Add-ons tùy chỉnh (Alt+W)"
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                    widgetGalleryOpen
                      ? "border-emerald-400/55 bg-emerald-500/24 text-white"
                      : "border-emerald-400/30 bg-emerald-500/12 text-emerald-100 hover:bg-emerald-500/22"
                  }`}
                >
                  {widgets.length > 0 ? `Widget (${widgets.length})` : "Widget"}
                </button>
                {getVisibleScreensForWorkspace(multiScreen, multiScreen.activeWorkspace).filter((s) => !s.minimized)
                  .length >= 2 && (
                  <button
                    type="button"
                    onClick={handleTileExtraScreens}
                    data-testid="vr-tile-screens"
                    title="Tự động xếp lưới các màn nổi trong không gian này"
                    className="whitespace-nowrap shrink-0 rounded-lg border border-white/12 bg-white/5 px-2 py-1.5 text-[11px] font-medium text-slate-200 hover:bg-white/12"
                  >
                    Xếp lưới
                  </button>
                )}
                <span className="mx-0.5 h-4 w-px shrink-0 bg-white/12" aria-hidden="true" />
              </>
            )}

            {workMode ? (
              <>
                {leftAvailable && (
                  <button
                    type="button"
                    onClick={() => {
                      setLeftOpen(true);
                      setLeftTab("inbox");
                      if (focusWin !== "none") setFocusWin("none");
                    }}
                    className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                      showLeftFull && activeLeftTab === "inbox"
                        ? "border-cyan-400/50 bg-cyan-500/20 text-white"
                        : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
                    }`}
                  >
                    {inboxBadge > 0 ? `Hộp thư (${inboxBadge})` : "Hộp thư"}
                  </button>
                )}
                {centerAvailable && (
                  <button
                    type="button"
                    onClick={() => {
                      setCenterOpen(true);
                      if (focusWin !== "none") setFocusWin("none");
                    }}
                    className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                      showCenterFull
                        ? "border-cyan-400/50 bg-cyan-500/20 text-white"
                        : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
                    }`}
                  >
                    {centerBot ? centerBot.name : "Màn chính"}
                  </button>
                )}
                {bots.slice(0, 2).filter((b) => b.id !== centerBot?.id).map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => openBotInSlot(b.id, "right")}
                    className="inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 rounded-lg border border-transparent px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:bg-white/8 hover:text-white"
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${statusColorClass(b.status)}`} />
                    <span className="max-w-[84px] truncate">{b.name}</span>
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => {
                    setRightOpen(true);
                    setRightTab("dispatch");
                    if (focusWin !== "none") setFocusWin("none");
                  }}
                  className="whitespace-nowrap shrink-0 rounded-lg border border-transparent px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:bg-white/8 hover:text-white"
                >
                  + Giao việc
                </button>
                <button
                  type="button"
                  disabled={bots.length === 0}
                  onClick={() => {
                    setBroadcastTargets((prev) => (prev.length > 0 ? prev : bots.map((b) => b.id)));
                    setBroadcastOpen((v) => !v);
                    setCustomPopoverOpen(false);
                    setSpawnMenuOpen(false);
                  }}
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors disabled:opacity-40 ${
                    broadcastOpen
                      ? "border-cyan-400/50 bg-cyan-500/20 text-white"
                      : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
                  }`}
                >
                  Gửi hàng loạt
                </button>
                {vrConfig.showToolsTab && (
                  <button
                    type="button"
                    onClick={() => {
                      setRightOpen(true);
                      setRightTab("tools");
                      if (focusWin !== "none") setFocusWin("none");
                    }}
                    className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                      showRightFull && activeRightTab === "tools"
                        ? "border-cyan-400/50 bg-cyan-500/20 text-white"
                        : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
                    }`}
                  >
                    Tiện ích
                  </button>
                )}
              </>
            ) : (
              CAMERA_OPTIONS.map((cam) => (
                <button
                  key={cam.id}
                  type="button"
                  onClick={() => handleCameraPreset(cam.id)}
                  className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                    cameraPreset === cam.id
                      ? "border-cyan-400/55 bg-cyan-500/20 text-white"
                      : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
                  }`}
                >
                  {cam.label}
                </button>
              ))
            )}

            <span className="mx-1 h-4 w-px shrink-0 bg-white/12" aria-hidden="true" />

            <button
              type="button"
              onClick={() => {
                setCustomPopoverOpen((v) => !v);
                setBroadcastOpen(false);
                setSpawnMenuOpen(false);
              }}
              className={`whitespace-nowrap shrink-0 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                customPopoverOpen
                  ? "border-cyan-400/55 bg-cyan-500/20 text-white"
                  : "border-white/12 bg-white/6 text-slate-100 hover:bg-white/12"
              }`}
            >
              Tùy chỉnh
            </button>

            {onOpenDeskSettings && (
              <button
                type="button"
                onClick={onOpenDeskSettings}
                className="whitespace-nowrap shrink-0 rounded-lg border border-transparent px-2 py-1.5 text-[11px] font-medium text-slate-300 hover:bg-white/8 hover:text-white"
              >
                Cài đặt
              </button>
            )}

            <button
              type="button"
              onClick={() => {
                setDockCollapsed(true);
                setCustomPopoverOpen(false);
                setBroadcastOpen(false);
                setSpawnMenuOpen(false);
              }}
              title="Thu gọn thanh dưới (H)"
              className="whitespace-nowrap shrink-0 rounded-lg border border-transparent px-2 py-1.5 text-[11px] font-medium text-slate-400 hover:bg-white/8 hover:text-white"
            >
              Thu gọn
            </button>
          </nav>
        )}
      </div>
        </>
      )}

      {/* Floating Spotlight Command Palette (Ctrl+K / /) */}
      <VRCommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        bots={bots}
        tasks={companyTasks}
        gates={gates}
        tickets={tickets}
        actions={paletteActions}
        onSelectBot={(botId) => openBotInSlot(botId, "center")}
        onSelectGate={() => {
          setWorkMode(true);
          setLeftOpen(true);
          setLeftTab("inbox");
        }}
        onSelectTicket={(ticketId) => onOpenTicket(ticketId)}
        onSelectTask={() => {
          setWorkMode(true);
          setLeftOpen(true);
          setLeftTab("tasks");
        }}
      />

      {/* Editable Per-User Quick Prompt Library */}
      <VRDeskPromptLibraryModal
        open={promptLibraryOpen}
        prompts={quickPrompts}
        onClose={() => setPromptLibraryOpen(false)}
        onSavePrompts={handleSaveQuickPrompts}
        onUsePrompt={(template) => {
          const expanded = expandQuickPrompt(template, {
            botName: centerBot?.name,
            taskTitle: centerBot?.activeTask?.title,
            userName: displayUserName,
          });
          setWorkMode(true);
          setCenterOpen(true);
          setCenterPrefill((prev) => ({ text: expanded, version: prev.version + 1 }));
        }}
      />

      {/* Start-of-Shift Briefing & End-of-Day Summary */}
      <VRDeskBriefingModal
        open={briefingOpen}
        userName={displayUserName}
        bots={bots}
        gates={gates}
        companyTasks={companyTasks}
        tickets={tickets}
        todos={todos}
        notes={notes}
        onClose={() => setBriefingOpen(false)}
        onSendToCenter={(text) => {
          setWorkMode(true);
          setCenterOpen(true);
          setCenterPrefill((prev) => ({ text, version: prev.version + 1 }));
        }}
        onCopySuccess={(msg) => showToast(msg)}
      />

      {/* Floating Quick-Action Bulk Command Launcher (Alt+B) — active in 3D mode or when explicitly opened in Desk OS */}
      {(deskViewMode === "vr3d" || bulkLauncherOpen) && (
        <VRBulkCommandLauncher
          open={bulkLauncherOpen}
          onToggleOpen={() => setBulkLauncherOpen((v) => !v)}
          onClose={() => setBulkLauncherOpen(false)}
          userKey={me.email}
          userName={displayUserName}
          uiOpacity={vrConfig.uiOpacity}
          containerRef={viewportRef}
          bots={bots}
          companyTasks={companyTasks}
          gates={gates}
          quickPrompts={quickPrompts}
          onResolveGate={handleResolveGateInline}
          onTaskAction={onTaskAction}
          onDispatchTask={onDispatchTask}
          onSpawnActiveBotGrid={handleSpawnActiveBotGrid}
          onStartQuickFocus={handleQuickFocusSweep}
          onAfterBulkAction={(msg) => {
            setRefreshTick((t) => t + 1);
            showToast(msg);
          }}
        />
      )}

      {/* Pluggable Widget & Custom Add-on Gallery Modal (Alt+W) */}
      <VRWidgetGalleryModal
        open={widgetGalleryOpen}
        activeWorkspaceName={multiScreen.workspaceNames[multiScreen.activeWorkspace]}
        activeWorkspaceId={multiScreen.activeWorkspace}
        widgets={widgets}
        customDefs={customWidgetDefs}
        maxFullSlots={maxFullWidgetSlots}
        onChangeMaxFullSlots={handleChangeMaxFullSlots}
        onClose={() => setWidgetGalleryOpen(false)}
        onAddWidget={handleAddWidget}
        onCreateCustomDef={handleCreateCustomWidgetDef}
        onDeleteCustomDef={handleDeleteCustomWidgetDef}
        onRemoveWidget={(id) => {
          const target = widgets.find((w) => w.id === id);
          if (target?.type === "sticky_note") removeStickyPadEntry(me.email, id);
          updateWidgets((prev) => prev.filter((w) => w.id !== id));
        }}
        onPromoteWidget={handlePromoteWidget}
        onMinimizeWidget={handleMinimizeWidget}
        onClearWorkspaceWidgets={() => {
          for (const w of widgets) {
            if (w.workspaceId === multiScreen.activeWorkspace && w.type === "sticky_note") {
              removeStickyPadEntry(me.email, w.id);
            }
          }
          updateWidgets((prev) => prev.filter((w) => w.workspaceId !== multiScreen.activeWorkspace));
        }}
      />
    </div>
  );
}
