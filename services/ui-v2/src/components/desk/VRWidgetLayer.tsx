/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useRef, useState } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import {
  formatCountdown,
  formatElapsedCompact,
  type DeskQuickPrompt,
  type DeskTodoItem,
  type PriorityAlertItem,
} from "./vrDeskTools";
import type { FocusSoundId } from "./vrFocusAudio";
import type { VirtualWorkspaceId } from "./vrMultiScreen";
import {
  computeSnappedMoveRect,
  computeSnappedResizeRect,
  createRafScheduler,
  renderGuidesIntoContainer,
  type ResizeEdge,
  type SpatialRect,
} from "./vrSpatialSnap";
import { VRBulkLauncherWidgetBody } from "./VRBulkLauncherWidgetBody";
import { summarizeBulkCounts } from "./vrBulkLauncher";
import { VRJiraSyncWidgetBody } from "./VRJiraSyncWidgetBody";
import type { JiraSyncedIssue, JiraSyncState } from "./vrJiraSync";
import { VRBaDevChatWidgetBody } from "./VRBaDevChatWidgetBody";
import type { BaDevDeskSummary, BaDevThread } from "./vrBaDevSync";
import { VRStickyMarkdownPad } from "./VRStickyMarkdownPad";
import {
  createDefaultStickyPad,
  loadStickyPads,
  removeStickyPadEntry,
  saveStickyPadEntry,
  saveStickyPads,
  STICKY_PAD_THEMES,
  summarizeStickyPadMarkdown,
  type StickyPadState,
} from "./vrStickyPad";
import {
  clampWidgetRect,
  getWidgetMeta,
  MAX_FULL_WIDGET_SLOTS,
  normalizeWidgetZIndices,
  partitionWorkspaceWidgets,
  type CustomWidgetDefinition,
  type DeskWidgetInstance,
} from "./vrWidgets";

interface VRWidgetLayerProps {
  stageRef: React.RefObject<HTMLDivElement | null>;
  widgets: DeskWidgetInstance[];
  customDefs: CustomWidgetDefinition[];
  activeWorkspace: VirtualWorkspaceId;
  userKey?: string | null;
  maxFullSlots?: number;
  dockCollapsed?: boolean;
  hideMinimalStrip?: boolean;
  snapEnabled: boolean;
  uiOpacity: number;
  otherRects?: SpatialRect[];
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  priorityQueue: PriorityAlertItem[];
  clockText: string;
  timerSeconds: number;
  timerRunning: boolean;
  onToggleTimer: () => void;
  onResetTimer: () => void;
  todos: DeskTodoItem[];
  onAddTodo: (text: string) => void;
  onToggleTodo: (id: string) => void;
  notes: string;
  onChangeNotes?: (text: string) => void;
  quickPrompts: DeskQuickPrompt[];
  onUsePrompt: (template: string) => void;
  focusSound: FocusSoundId;
  focusVolume: number;
  onChangeSound: (sound: FocusSoundId) => void;
  onChangeVolume: (vol: number) => void;
  onOpenBotInCenter: (botId: string) => void;
  onResolveGate: (gate: PendingGate, resolution: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "cancel" | "force", task: BotTask) => Promise<void>;
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
  onSpawnActiveBotGrid?: (botIds: string[]) => void;
  onStartQuickFocus?: () => void;
  onOpenFullBulkLauncher?: () => void;
  onAfterBulkAction?: (msg: string) => void;
  onSendJiraPromptToCenter?: (prompt: string, issue: JiraSyncedIssue) => void;
  onJiraSyncComplete?: (state: JiraSyncState) => void;
  onSendBaDevContextToCenter?: (prompt: string, thread: BaDevThread) => void;
  onChangeWidgets: (updater: (prev: DeskWidgetInstance[]) => DeskWidgetInstance[]) => void;
  onChangeCustomDefs: (updater: (prev: CustomWidgetDefinition[]) => CustomWidgetDefinition[]) => void;
  onPromoteWidget?: (id: string) => void;
  onMinimizeWidget?: (id: string) => void;
  onDragStateChange: (active: boolean) => void;
}

const SOUND_OPTIONS: Array<{ id: FocusSoundId; label: string }> = [
  { id: "off", label: "Tắt" },
  { id: "rain", label: "Mưa" },
  { id: "brown", label: "Nâu" },
  { id: "breeze", label: "Gió" },
];

function statusDot(status: string): string {
  switch (status) {
    case "working":
      return "bg-emerald-400";
    case "waiting":
      return "bg-amber-400";
    case "blocked":
      return "bg-rose-400";
    default:
      return "bg-slate-400";
  }
}

export function VRWidgetLayer({
  stageRef,
  widgets,
  customDefs,
  activeWorkspace,
  userKey,
  maxFullSlots: maxFullSlotsProp = MAX_FULL_WIDGET_SLOTS,
  dockCollapsed = false,
  hideMinimalStrip = false,
  snapEnabled,
  uiOpacity,
  otherRects = [],
  bots,
  gates,
  companyTasks,
  priorityQueue,
  clockText,
  timerSeconds,
  timerRunning,
  onToggleTimer,
  onResetTimer,
  todos,
  onAddTodo,
  onToggleTodo,
  notes,
  quickPrompts,
  onUsePrompt,
  focusSound,
  focusVolume,
  onChangeSound,
  onChangeVolume,
  onOpenBotInCenter,
  onResolveGate,
  onTaskAction,
  onDispatchTask,
  onSpawnActiveBotGrid,
  onStartQuickFocus,
  onOpenFullBulkLauncher,
  onAfterBulkAction,
  onSendJiraPromptToCenter,
  onJiraSyncComplete,
  onSendBaDevContextToCenter,
  onChangeWidgets,
  onChangeCustomDefs,
  onPromoteWidget,
  onMinimizeWidget,
  onDragStateChange,
}: VRWidgetLayerProps) {
  const widgetRefs = useRef<Map<string, HTMLElement>>(new Map());
  const guideLayerRef = useRef<HTMLDivElement>(null);
  const hudRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{
    id: string;
    mode: "drag" | "resize";
    edge: ResizeEdge;
    startX: number;
    startY: number;
    origin: SpatialRect;
    others: SpatialRect[];
    lastRect: SpatialRect;
    minW: number;
    minH: number;
    stageW: number;
    stageH: number;
    el: HTMLElement | null;
  } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [baDevSummary, setBaDevSummary] = useState<BaDevDeskSummary>({
    threadCount: 0,
    openBlockers: 0,
    decisionCount: 0,
  });
  const [stickyPads, setStickyPads] = useState<Record<string, StickyPadState>>(() => loadStickyPads(userKey));
  const stickyPadsRef = useRef(stickyPads);
  const stickySaveTimerRef = useRef<number | null>(null);

  useEffect(() => {
    stickyPadsRef.current = stickyPads;
  }, [stickyPads]);

  useEffect(() => {
    setStickyPads(loadStickyPads(userKey));
  }, [userKey]);

  useEffect(() => {
    return () => {
      if (stickySaveTimerRef.current) {
        window.clearTimeout(stickySaveTimerRef.current);
        stickySaveTimerRef.current = null;
        saveStickyPads(userKey, stickyPadsRef.current);
      }
    };
  }, [userKey]);

  const handleUpdateStickyPad = (widgetId: string, next: StickyPadState, immediate = false) => {
    setStickyPads((prev) => {
      const updated = { ...prev, [widgetId]: next };
      stickyPadsRef.current = updated;
      return updated;
    });
    if (stickySaveTimerRef.current) {
      window.clearTimeout(stickySaveTimerRef.current);
      stickySaveTimerRef.current = null;
    }
    if (immediate) {
      saveStickyPadEntry(userKey, widgetId, next);
    } else {
      stickySaveTimerRef.current = window.setTimeout(() => {
        saveStickyPads(userKey, stickyPadsRef.current);
        stickySaveTimerRef.current = null;
      }, 220);
    }
  };

  const getStickyPadFor = (widgetId: string): StickyPadState =>
    stickyPads[widgetId] ?? createDefaultStickyPad("");

  const { full: fullWidgets, minimal: minimalWidgets, maxFullSlots } = partitionWorkspaceWidgets(
    widgets,
    activeWorkspace,
    maxFullSlotsProp,
  );

  const bringToFront = (id: string) => {
    onChangeWidgets((prev) => normalizeWidgetZIndices(prev, id));
  };

  const startInteraction = (
    w: DeskWidgetInstance,
    mode: "drag" | "resize",
    edge: ResizeEdge,
    e: React.PointerEvent,
  ) => {
    if (w.locked) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    } catch {
      /* ignore synthetic pointer capture */
    }
    bringToFront(w.id);
    const customDef = w.customDefId ? customDefs.find((d) => d.id === w.customDefId) : null;
    const meta = getWidgetMeta(w.type, customDef);
    const stageRect = stageRef.current?.getBoundingClientRect();
    const stageW = stageRect?.width ?? 1360;
    const stageH = stageRect?.height ?? 700;
    const siblings: SpatialRect[] = fullWidgets
      .filter((x: DeskWidgetInstance) => x.id !== w.id)
      .map((x: DeskWidgetInstance) => ({ x: x.x, y: x.y, width: x.width, height: x.height }));
    const origin: SpatialRect = { x: w.x, y: w.y, width: w.width, height: w.height };
    const el = widgetRefs.current.get(w.id) ?? null;
    if (el) el.classList.add("is-interacting");
    stageRef.current?.classList.add("vr-spatial-stage-interacting");

    dragRef.current = {
      id: w.id,
      mode,
      edge,
      startX: e.clientX,
      startY: e.clientY,
      origin,
      others: [...otherRects, ...siblings],
      lastRect: origin,
      minW: meta.minWidth,
      minH: meta.minHeight,
      stageW,
      stageH,
      el,
    };
    setDragging(true);
    onDragStateChange(true);
  };

  useEffect(() => {
    if (!dragging) return undefined;
    const scheduler = createRafScheduler();

    const applyPreview = (dx: number, dy: number, altKey: boolean) => {
      const ds = dragRef.current;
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
              { snapEnabled, bypassSnap: altKey, minVisibleTop: 48 },
            )
          : computeSnappedResizeRect(
              ds.origin,
              dx,
              dy,
              ds.edge,
              ds.stageW,
              ds.stageH,
              ds.others,
              { snapEnabled, bypassSnap: altKey, minWidth: ds.minW, minHeight: ds.minH },
            );

      ds.lastRect = result.rect;
      if (ds.el) {
        ds.el.style.left = `${result.rect.x}px`;
        ds.el.style.top = `${result.rect.y}px`;
        ds.el.style.width = `${result.rect.width}px`;
        ds.el.style.height = `${result.rect.height}px`;
      }
      renderGuidesIntoContainer(guideLayerRef.current, result.guides);

      const hud = hudRef.current;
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
      const ds = dragRef.current;
      if (!ds) return;
      const dx = e.clientX - ds.startX;
      const dy = e.clientY - ds.startY;
      const alt = e.altKey;
      scheduler.schedule(() => applyPreview(dx, dy, alt));
    };

    const onUp = () => {
      scheduler.flush();
      const ds = dragRef.current;
      if (ds) {
        ds.el?.classList.remove("is-interacting");
        const finalRect = ds.lastRect;
        const targetId = ds.id;
        const stageW = ds.stageW;
        const stageH = ds.stageH;
        onChangeWidgets((prev) =>
          prev.map((w) => {
            if (w.id !== targetId) return w;
            const customDef = w.customDefId ? customDefs.find((d) => d.id === w.customDefId) : null;
            return clampWidgetRect({ ...w, ...finalRect }, stageW, stageH, customDef);
          }),
        );
      }
      renderGuidesIntoContainer(guideLayerRef.current, []);
      if (hudRef.current) hudRef.current.style.opacity = "0";
      stageRef.current?.classList.remove("vr-spatial-stage-interacting");
      dragRef.current = null;
      setDragging(false);
      onDragStateChange(false);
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
  }, [customDefs, dragging, onChangeWidgets, onDragStateChange, snapEnabled, stageRef]);

  if (fullWidgets.length === 0 && minimalWidgets.length === 0) return null;

  const workingCount = bots.filter((b) => b.status === "working").length;
  const blockedCount = bots.filter((b) => b.status === "blocked" || b.status === "waiting").length;
  const failedTasksCount = companyTasks.filter((t) => normalizeDeskTaskBucket(t.status) === "failed").length;
  const bgGlass = `rgba(9, 14, 26, ${Math.min(0.95, Math.max(0.76, uiOpacity - 0.03)).toFixed(2)})`;

  const getMinimalReadout = (
    w: DeskWidgetInstance,
    customDef?: CustomWidgetDefinition | null,
  ): { text: string; dotClass: string } => {
    switch (w.type) {
      case "agent_pulse":
        return blockedCount > 0
          ? { text: `${blockedCount} chặn`, dotClass: "bg-amber-400" }
          : { text: `${workingCount} chạy`, dotClass: workingCount > 0 ? "bg-emerald-400" : "bg-slate-500" };
      case "priority_feed":
        return priorityQueue.length > 0
          ? { text: `${priorityQueue.length} khẩn`, dotClass: "bg-rose-400" }
          : { text: "Ổn", dotClass: "bg-emerald-400" };
      case "kpi_sla":
        return failedTasksCount > 0
          ? { text: `${failedTasksCount} lỗi`, dotClass: "bg-rose-400" }
          : { text: `${gates.length} gate`, dotClass: gates.length > 0 ? "bg-amber-400" : "bg-sky-400" };
      case "clock_focus":
        return {
          text: timerRunning ? formatCountdown(timerSeconds) : clockText,
          dotClass: timerRunning ? "bg-emerald-400" : "bg-slate-400",
        };
      case "todo_list": {
        const done = todos.filter((t) => t.done).length;
        return { text: `${done}/${todos.length}`, dotClass: done < todos.length ? "bg-sky-400" : "bg-emerald-400" };
      }
      case "sticky_note": {
        const pad = stickyPads[w.id];
        const theme = STICKY_PAD_THEMES[pad?.color ?? "amber"];
        return {
          text: summarizeStickyPadMarkdown(pad?.content ?? ""),
          dotClass: theme.dotClass,
        };
      }
      case "quick_prompts":
        return { text: `${quickPrompts.length} lệnh`, dotClass: "bg-indigo-400" };
      case "bulk_launcher": {
        const bulk = summarizeBulkCounts(companyTasks, gates, bots);
        return bulk.actionableTotal > 0
          ? { text: `${bulk.actionableTotal} todo`, dotClass: bulk.failedTasks.length > 0 ? "bg-rose-400" : "bg-amber-400" }
          : { text: `${bulk.workingBots.length} run`, dotClass: "bg-emerald-400" };
      }
      case "jira_mcp_sync":
        return { text: "RAI MCP", dotClass: "bg-sky-400" };
      case "ba_dev_chat":
        return baDevSummary.openBlockers > 0
          ? { text: `${baDevSummary.openBlockers} block`, dotClass: "bg-rose-400" }
          : baDevSummary.threadCount > 0
            ? { text: `${baDevSummary.threadCount} kênh`, dotClass: "bg-emerald-400" }
            : { text: "Live", dotClass: "bg-violet-400" };
      case "focus_audio": {
        const label = SOUND_OPTIONS.find((s) => s.id === focusSound)?.label ?? "Tắt";
        return { text: label, dotClass: focusSound === "off" ? "bg-slate-500" : "bg-emerald-400" };
      }
      case "custom_addon": {
        if (!customDef) return { text: "Đã xóa", dotClass: "bg-slate-600" };
        if (customDef.kind === "metric_card") {
          const val = customDef.metricValue ?? 0;
          const tgt = customDef.metricTarget ? `/${customDef.metricTarget}` : "";
          return { text: `${val}${tgt}`, dotClass: "bg-emerald-400" };
        }
        if (customDef.kind === "link_board") {
          return { text: `${customDef.links?.length ?? 0} link`, dotClass: "bg-sky-400" };
        }
        if (customDef.kind === "embed_frame") {
          return { text: "Tạm ngủ", dotClass: "bg-slate-400" };
        }
        const items = customDef.items ?? [];
        const done = items.filter((it) => it.done).length;
        return { text: `${done}/${items.length}`, dotClass: "bg-emerald-400" };
      }
    }
    return { text: "Widget", dotClass: "bg-slate-400" };
  };

  const stripBottomClass = dockCollapsed ? "bottom-[48px]" : "bottom-[74px]";

  return (
    <>
      {/* Isolated stacking context: full widgets (z: 10..60) can NEVER cover the minimal strip */}
      <div className="pointer-events-none absolute inset-0 z-[20]" data-testid="vr-widgets-layer">
        <div ref={guideLayerRef} className="pointer-events-none absolute inset-0 z-[80]" />
        <div ref={hudRef} className="vr-snap-hud" style={{ opacity: 0, transition: "opacity 110ms ease" }} />
        {fullWidgets.map((w: DeskWidgetInstance) => {
          const customDef = w.customDefId ? customDefs.find((d) => d.id === w.customDefId) : null;
          const meta = getWidgetMeta(w.type, customDef);
          const stickyPad = w.type === "sticky_note" ? getStickyPadFor(w.id) : null;
          const stickyTheme = stickyPad ? STICKY_PAD_THEMES[stickyPad.color] : null;
          const displayTitle = stickyPad ? stickyPad.title : meta.title;
          return (
          <section
            key={w.id}
            ref={(node) => {
              if (node) widgetRefs.current.set(w.id, node);
              else widgetRefs.current.delete(w.id);
            }}
            onPointerDown={() => bringToFront(w.id)}
            style={{
              left: w.x,
              top: w.y,
              width: w.width,
              height: w.height,
              zIndex: w.z,
              background: stickyTheme ? stickyTheme.surface : bgGlass,
              borderColor: stickyTheme ? stickyTheme.border : undefined,
            }}
            className="vr-spatial-window is-free pointer-events-auto overflow-hidden"
            aria-label={`Widget ${displayTitle}`}
            data-testid={`vr-widget-${w.id}`}
          >
            {/* Minimal Widget Drag Bar */}
            <div
              onPointerDown={(e) => {
                if ((e.target as HTMLElement).closest("button")) return;
                startInteraction(w, "drag", "se", e);
              }}
              style={stickyTheme ? { background: stickyTheme.headerBg } : undefined}
              className={`flex h-7 shrink-0 items-center justify-between gap-1.5 border-b border-slate-200/10 bg-white/[0.025] px-2.5 ${
                w.locked ? "cursor-default" : "vr-window-drag-handle"
              }`}
            >
              <div className="flex min-w-0 items-center gap-1.5">
                {stickyTheme && <span className={`h-2 w-2 shrink-0 rounded-full ${stickyTheme.dotClass}`} />}
                <span className="truncate text-[10.5px] font-semibold text-slate-100">{displayTitle}</span>
                {meta.group === "core" && (
                  <span className="rounded bg-sky-500/18 px-1 py-px text-[8.5px] font-semibold uppercase tracking-wide text-sky-200">
                    Core
                  </span>
                )}
              </div>
              <div className="flex shrink-0 items-center gap-0.5">
                <button
                  type="button"
                  title={w.pinnedAcrossWorkspaces ? "Bỏ ghim xuyên không gian" : "Ghim widget ở mọi không gian"}
                  onClick={() =>
                    onChangeWidgets((prev) =>
                      prev.map((x) =>
                        x.id === w.id ? { ...x, pinnedAcrossWorkspaces: !x.pinnedAcrossWorkspaces } : x,
                      ),
                    )
                  }
                  className={`rounded px-1 py-0.5 text-[9.5px] ${
                    w.pinnedAcrossWorkspaces ? "bg-sky-500/25 text-sky-100" : "text-slate-400 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  {w.pinnedAcrossWorkspaces ? "Ghim" : "○"}
                </button>
                <button
                  type="button"
                  title={w.locked ? "Mở khóa kéo thả" : "Khóa vị trí widget"}
                  onClick={() =>
                    onChangeWidgets((prev) => prev.map((x) => (x.id === w.id ? { ...x, locked: !x.locked } : x)))
                  }
                  className={`rounded px-1 py-0.5 text-[9.5px] ${
                    w.locked ? "bg-amber-500/22 text-amber-100" : "text-slate-400 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  {w.locked ? "Khóa" : "Mở"}
                </button>
                <button
                  type="button"
                  title="Thu gọn vào khay Minimal"
                  onClick={() => {
                    if (onMinimizeWidget) onMinimizeWidget(w.id);
                    else {
                      onChangeWidgets((prev) =>
                        prev.map((x) => (x.id === w.id ? { ...x, displayMode: "minimal" as const } : x)),
                      );
                    }
                  }}
                  data-testid={`vr-widget-min-${w.id}`}
                  className="rounded px-1.5 py-0.5 text-[11px] leading-none text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  −
                </button>
                <button
                  type="button"
                  title="Gỡ widget khỏi bàn"
                  onClick={() => {
                    if (w.type === "sticky_note") removeStickyPadEntry(userKey, w.id);
                    onChangeWidgets((prev) => prev.filter((x) => x.id !== w.id));
                  }}
                  className="rounded px-1 py-0.5 text-[12px] leading-none text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                >
                  ×
                </button>
              </div>
            </div>

            {/* Widget Body */}
            <div className="min-h-0 flex-1 overflow-y-auto p-2.5 text-xs">
              {w.type === "kpi_sla" && (
                <div className="grid h-full grid-cols-2 gap-1.5">
                  <div className="flex flex-col justify-center rounded-xl border border-white/8 bg-white/[0.03] px-2.5 py-1.5">
                    <span className="text-[10px] text-slate-400">Agent chạy</span>
                    <span className="font-mono text-base font-bold tabular-nums text-emerald-300">{workingCount}</span>
                  </div>
                  <div className="flex flex-col justify-center rounded-xl border border-white/8 bg-white/[0.03] px-2.5 py-1.5">
                    <span className="text-[10px] text-slate-400">Gate chờ</span>
                    <span className={`font-mono text-base font-bold tabular-nums ${gates.length > 0 ? "text-amber-300" : "text-slate-200"}`}>
                      {gates.length}
                    </span>
                  </div>
                  <div className="flex flex-col justify-center rounded-xl border border-white/8 bg-white/[0.03] px-2.5 py-1.5">
                    <span className="text-[10px] text-slate-400">Task lỗi</span>
                    <span className={`font-mono text-base font-bold tabular-nums ${failedTasksCount > 0 ? "text-rose-300" : "text-slate-200"}`}>
                      {failedTasksCount}
                    </span>
                  </div>
                  <div className="flex flex-col justify-center rounded-xl border border-white/8 bg-white/[0.03] px-2.5 py-1.5">
                    <span className="text-[10px] text-slate-400">Cần xử lý</span>
                    <span className={`font-mono text-base font-bold tabular-nums ${blockedCount > 0 ? "text-amber-200" : "text-slate-200"}`}>
                      {blockedCount}
                    </span>
                  </div>
                </div>
              )}

              {w.type === "clock_focus" && (
                <div className="flex h-full flex-col justify-between gap-2">
                  <div className="flex items-baseline justify-between">
                    <span className="font-mono text-lg font-bold tabular-nums text-slate-100">{clockText}</span>
                    <span className="font-mono text-sm font-semibold tabular-nums text-sky-300">
                      {formatCountdown(timerSeconds)}
                    </span>
                  </div>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={onToggleTimer}
                      className="flex-1 rounded-lg border border-sky-400/40 bg-sky-500/20 py-1.5 text-[11px] font-semibold text-white hover:bg-sky-500/30"
                    >
                      {timerRunning ? "Tạm dừng" : "Tập trung"}
                    </button>
                    <button
                      type="button"
                      onClick={onResetTimer}
                      className="rounded-lg border border-white/12 bg-white/5 px-2.5 py-1.5 text-[11px] text-slate-300 hover:bg-white/12"
                    >
                      Đặt lại
                    </button>
                  </div>
                </div>
              )}

              {w.type === "todo_list" && (
                <WidgetTodoBody todos={todos} onAddTodo={onAddTodo} onToggleTodo={onToggleTodo} />
              )}

              {w.type === "sticky_note" && stickyPad && (
                <VRStickyMarkdownPad
                  widgetId={w.id}
                  pad={stickyPad}
                  deskNotesFallback={notes}
                  onUpdatePad={handleUpdateStickyPad}
                />
              )}

              {w.type === "quick_prompts" && (
                <div className="flex flex-wrap gap-1.5">
                  {quickPrompts.length === 0 ? (
                    <span className="text-[11px] text-slate-400">Chưa có lệnh mẫu cá nhân.</span>
                  ) : (
                    quickPrompts.map((qp) => (
                      <button
                        key={qp.id}
                        type="button"
                        onClick={() => onUsePrompt(qp.prompt)}
                        title={qp.prompt}
                        className="rounded-lg border border-sky-400/28 bg-sky-500/12 px-2 py-1 text-[11px] font-medium text-sky-100 hover:bg-sky-500/24"
                      >
                        {qp.label}
                      </button>
                    ))
                  )}
                </div>
              )}

              {w.type === "focus_audio" && (
                <div className="flex h-full flex-col justify-between gap-2">
                  <div className="grid grid-cols-4 gap-1">
                    {SOUND_OPTIONS.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => onChangeSound(opt.id)}
                        className={`rounded-md border py-1 text-[10.5px] font-medium ${
                          focusSound === opt.id
                            ? "border-sky-400/55 bg-sky-500/24 text-white"
                            : "border-white/10 bg-white/[0.03] text-slate-300 hover:bg-white/10"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                  <label className="flex items-center gap-2 text-[10.5px] text-slate-400">
                    <span>Âm lượng</span>
                    <input
                      type="range"
                      min={0}
                      max={1}
                      step={0.05}
                      value={focusVolume}
                      onChange={(e) => onChangeVolume(Number(e.target.value))}
                      className="min-w-0 flex-1 accent-sky-400"
                    />
                  </label>
                </div>
              )}

              {w.type === "agent_pulse" && (
                <div className="flex flex-col gap-1">
                  {bots.length === 0 ? (
                    <span className="text-[11px] text-slate-400">Chưa có agent nào.</span>
                  ) : (
                    bots.slice(0, 10).map((b) => (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() => onOpenBotInCenter(b.id)}
                        className="flex items-center justify-between gap-2 rounded-lg border border-white/8 bg-white/[0.03] px-2 py-1.5 text-left hover:border-sky-400/40 hover:bg-sky-500/12"
                      >
                        <span className="flex min-w-0 items-center gap-1.5">
                          <span className={`h-2 w-2 shrink-0 rounded-full ${statusDot(b.status)}`} />
                          <span className="truncate text-[11px] font-medium text-slate-100">{b.name}</span>
                        </span>
                        <span className="shrink-0 text-[10px] text-slate-400">{b.status}</span>
                      </button>
                    ))
                  )}
                </div>
              )}

              {w.type === "bulk_launcher" && (
                <VRBulkLauncherWidgetBody
                  bots={bots}
                  companyTasks={companyTasks}
                  gates={gates}
                  onResolveGate={onResolveGate}
                  onTaskAction={onTaskAction}
                  onDispatchTask={onDispatchTask}
                  onSpawnActiveBotGrid={onSpawnActiveBotGrid}
                  onStartQuickFocus={onStartQuickFocus}
                  onOpenFullLauncher={onOpenFullBulkLauncher}
                  onAfterBulkAction={onAfterBulkAction}
                />
              )}

              {w.type === "jira_mcp_sync" && (
                <VRJiraSyncWidgetBody
                  onSendIssueToCenter={(prompt, issue) => {
                    if (onSendJiraPromptToCenter) onSendJiraPromptToCenter(prompt, issue);
                    else onUsePrompt(prompt);
                  }}
                  onSyncComplete={onJiraSyncComplete}
                />
              )}

              {w.type === "ba_dev_chat" && (
                <VRBaDevChatWidgetBody
                  onSendContextToCenter={(prompt, thread) => {
                    if (onSendBaDevContextToCenter) onSendBaDevContextToCenter(prompt, thread);
                    else onUsePrompt(prompt);
                  }}
                  onSummaryChange={setBaDevSummary}
                />
              )}

              {w.type === "priority_feed" && (
                <div className="flex flex-col gap-1.5">
                  {priorityQueue.length === 0 ? (
                    <span className="text-[11px] text-slate-400">Không có việc khẩn.</span>
                  ) : (
                    priorityQueue.slice(0, 5).map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-col gap-1 rounded-lg border border-white/10 bg-white/[0.035] p-2"
                      >
                        <div className="flex items-center justify-between text-[9.5px] text-slate-400">
                          <span className="font-semibold text-amber-200">{item.severity.toUpperCase()}</span>
                          {item.ageMin !== null && <span>{formatElapsedCompact(item.ageMin)}</span>}
                        </div>
                        <div className="line-clamp-2 text-[11px] font-medium text-slate-100">{item.title}</div>
                        {item.kind === "gate" && item.gate && (
                          <div className="flex gap-1 pt-0.5">
                            <button
                              type="button"
                              onClick={() => void onResolveGate(item.gate!, "approve")}
                              className="rounded border border-emerald-400/40 bg-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-100"
                            >
                              Duyệt
                            </button>
                            <button
                              type="button"
                              onClick={() => void onResolveGate(item.gate!, "reject")}
                              className="rounded border border-rose-400/35 bg-rose-500/15 px-2 py-0.5 text-[10px] text-rose-100"
                            >
                              Từ chối
                            </button>
                          </div>
                        )}
                      </div>
                    ))
                  )}
                </div>
              )}

              {w.type === "custom_addon" && (
                customDef ? (
                  <CustomAddonWidgetBody
                    def={customDef}
                    onUpdateDef={(updater) =>
                      onChangeCustomDefs((prev) => prev.map((d) => (d.id === customDef.id ? updater(d) : d)))
                    }
                  />
                ) : (
                  <div className="flex h-full items-center justify-center text-center text-[11px] text-slate-400">
                    Widget tùy chỉnh này đã bị xóa.
                  </div>
                )
              )}
            </div>

            {!w.locked && (
              <>
                <div role="presentation" onPointerDown={(e) => startInteraction(w, "resize", "e", e)} className="vr-resize-e" />
                <div role="presentation" onPointerDown={(e) => startInteraction(w, "resize", "w", e)} className="vr-resize-w" />
                <div role="presentation" onPointerDown={(e) => startInteraction(w, "resize", "s", e)} className="vr-resize-s" />
                <div role="presentation" onPointerDown={(e) => startInteraction(w, "resize", "sw", e)} className="vr-resize-sw" />
                <div role="presentation" onPointerDown={(e) => startInteraction(w, "resize", "se", e)} className="vr-resize-handle" title="Kéo đổi cỡ widget (giữ Alt để tự do)" />
              </>
            )}
          </section>
        );
      })}
      </div>

      {/* macOS-style Minimal Widget Strip: sibling stacking layer above all full widgets, below dock popovers & modals */}
      {!hideMinimalStrip && minimalWidgets.length > 0 && (
        <div
          className={`pointer-events-auto absolute left-1/2 z-[28] flex max-w-[92vw] -translate-x-1/2 items-center gap-1.5 overflow-x-auto rounded-2xl border border-slate-200/18 px-2 py-1.5 shadow-2xl ${stripBottomClass}`}
          style={{ background: "rgba(9, 14, 26, 0.92)" }}
          aria-label="Khay widget thu gọn"
          data-testid="vr-widgets-minimal-strip"
        >
          <span
            className="shrink-0 border-r border-white/12 pr-2 font-mono text-[10px] font-semibold tabular-nums text-slate-400"
            title={`Số slot hiển thị đầy đủ đang dùng trên tối đa ${maxFullSlots}`}
          >
            {`Full ${fullWidgets.length}/${maxFullSlots}`}
          </span>
          {minimalWidgets.map((w: DeskWidgetInstance) => {
            const customDef = w.customDefId ? customDefs.find((d) => d.id === w.customDefId) : null;
            const meta = getWidgetMeta(w.type, customDef);
            const minimalTitle = w.type === "sticky_note" && stickyPads[w.id]?.title ? stickyPads[w.id].title : meta.title;
            const readout = getMinimalReadout(w, customDef);
            return (
              <div
                key={w.id}
                className="flex shrink-0 items-center gap-1 rounded-xl border border-white/12 bg-white/[0.045] pl-2 pr-1 py-1 text-[11px] hover:border-sky-400/45 hover:bg-sky-500/12"
                data-testid={`vr-widget-minimal-${w.id}`}
              >
                <button
                  type="button"
                  onClick={() => {
                    if (onPromoteWidget) onPromoteWidget(w.id);
                    else {
                      onChangeWidgets((prev) =>
                        prev.map((x) => (x.id === w.id ? { ...x, displayMode: "full" as const } : x)),
                      );
                    }
                  }}
                  title={`Mở đầy đủ ${minimalTitle} (tự thu gọn widget cũ nhất nếu đã đầy ${maxFullSlots} slot)`}
                  className="flex items-center gap-1.5 text-left"
                >
                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${readout.dotClass}`} />
                  <span className="max-w-[110px] truncate font-medium text-slate-100">{minimalTitle}</span>
                  <span className="font-mono text-[10px] tabular-nums text-slate-400">{readout.text}</span>
                </button>
                <button
                  type="button"
                  aria-label={`Gỡ ${minimalTitle}`}
                  onClick={() => {
                    if (w.type === "sticky_note") removeStickyPadEntry(userKey, w.id);
                    onChangeWidgets((prev) => prev.filter((x) => x.id !== w.id));
                  }}
                  className="ml-0.5 rounded px-1 text-[11px] leading-none text-slate-500 hover:bg-rose-500/20 hover:text-rose-200"
                >
                  ×
                </button>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}

function WidgetTodoBody({
  todos,
  onAddTodo,
  onToggleTodo,
}: {
  todos: DeskTodoItem[];
  onAddTodo: (text: string) => void;
  onToggleTodo: (id: string) => void;
}) {
  const [draft, setDraft] = useState("");
  return (
    <div className="flex flex-col gap-1.5">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const clean = draft.trim();
          if (!clean) return;
          onAddTodo(clean);
          setDraft("");
        }}
        className="flex gap-1"
      >
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Thêm việc…"
          className="min-w-0 flex-1 rounded-md border border-white/12 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 outline-none"
        />
        <button
          type="submit"
          className="rounded-md border border-sky-400/40 bg-sky-500/20 px-2 py-1 text-[11px] font-semibold text-white"
        >
          +
        </button>
      </form>
      <ul className="flex flex-col gap-1">
        {todos.slice(0, 10).map((t) => (
          <li key={t.id} className="flex items-center gap-1.5 rounded-md bg-white/[0.03] px-2 py-1">
            <input type="checkbox" checked={t.done} onChange={() => onToggleTodo(t.id)} className="accent-sky-400" />
            <span className={`truncate text-[11px] ${t.done ? "text-slate-500 line-through" : "text-slate-100"}`}>
              {t.text}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function CustomAddonWidgetBody({
  def,
  onUpdateDef,
}: {
  def: CustomWidgetDefinition;
  onUpdateDef: (updater: (prev: CustomWidgetDefinition) => CustomWidgetDefinition) => void;
}) {
  const [draftItem, setDraftItem] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  if (def.kind === "metric_card") {
    const val = def.metricValue ?? 0;
    const target = def.metricTarget && def.metricTarget > 0 ? def.metricTarget : null;
    const pct = target ? Math.min(100, Math.round((Math.max(0, val) / target) * 100)) : null;
    return (
      <div className="flex h-full flex-col justify-between gap-2">
        <div>
          <div className="flex items-baseline gap-1.5">
            <span className="font-mono text-2xl font-bold tabular-nums text-sky-200">{val}</span>
            {def.metricUnit && <span className="text-[11px] text-slate-400">{def.metricUnit}</span>}
            {target !== null && (
              <span className="ml-auto font-mono text-[10.5px] tabular-nums text-slate-400">{`/ ${target}`}</span>
            )}
          </div>
          {pct !== null && (
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full bg-sky-400 transition-all" style={{ width: `${pct}%` }} />
            </div>
          )}
        </div>
        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={() => onUpdateDef((d) => ({ ...d, metricValue: (d.metricValue ?? 0) - 1 }))}
            className="flex-1 rounded-lg border border-white/12 bg-white/[0.04] py-1 text-sm font-semibold text-slate-200 hover:bg-white/12"
          >
            −1
          </button>
          <button
            type="button"
            onClick={() => onUpdateDef((d) => ({ ...d, metricValue: (d.metricValue ?? 0) + 1 }))}
            className="flex-1 rounded-lg border border-sky-400/40 bg-sky-500/20 py-1 text-sm font-semibold text-white hover:bg-sky-500/30"
          >
            +1
          </button>
        </div>
      </div>
    );
  }

  if (def.kind === "link_board") {
    const links = def.links ?? [];
    if (links.length === 0) {
      return <span className="text-[11px] text-slate-400">Chưa có đường dẫn hợp lệ.</span>;
    }
    return (
      <div className="flex flex-wrap gap-1.5">
        {links.map((l) => (
          <a
            key={l.id}
            href={l.url}
            target="_blank"
            rel="noopener noreferrer"
            className="rounded-lg border border-sky-400/28 bg-sky-500/12 px-2.5 py-1.5 text-[11px] font-medium text-sky-100 hover:bg-sky-500/24"
          >
            {`${l.label} ↗`}
          </a>
        ))}
      </div>
    );
  }

  if (def.kind === "embed_frame") {
    if (!def.embedUrl) {
      return <span className="text-[11px] text-slate-400">URL nhúng không hợp lệ (chỉ hỗ trợ http/https).</span>;
    }
    return (
      <div className="flex h-full flex-col gap-1.5">
        <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
          <span className="truncate">{def.embedUrl}</span>
          <button
            type="button"
            onClick={() => setReloadKey((k) => k + 1)}
            className="shrink-0 rounded border border-white/12 px-1.5 py-0.5 text-slate-200 hover:bg-white/10"
          >
            Tải lại
          </button>
        </div>
        <iframe
          key={reloadKey}
          src={def.embedUrl}
          title={def.title}
          sandbox="allow-scripts allow-same-origin allow-forms"
          referrerPolicy="no-referrer"
          className="min-h-0 w-full flex-1 rounded-lg border border-white/10 bg-[#070b14]"
        />
      </div>
    );
  }

  const items = def.items ?? [];
  return (
    <div className="flex flex-col gap-1.5">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const clean = draftItem.trim();
          if (!clean) return;
          onUpdateDef((d) => ({
            ...d,
            items: [{ id: `ci_${Date.now()}`, text: clean, done: false }, ...(d.items ?? [])],
          }));
          setDraftItem("");
        }}
        className="flex gap-1"
      >
        <input
          value={draftItem}
          onChange={(e) => setDraftItem(e.target.value)}
          placeholder="Thêm mục…"
          className="min-w-0 flex-1 rounded-md border border-white/12 bg-[#0d1527] px-2 py-1 text-[11px] text-slate-100 outline-none"
        />
        <button
          type="submit"
          className="rounded-md border border-sky-400/40 bg-sky-500/20 px-2 py-1 text-[11px] font-semibold text-white"
        >
          +
        </button>
      </form>
      <ul className="flex flex-col gap-1">
        {items.map((it) => (
          <li key={it.id} className="flex items-center gap-1.5 rounded-md bg-white/[0.03] px-2 py-1">
            <input
              type="checkbox"
              checked={it.done}
              onChange={() =>
                onUpdateDef((d) => ({
                  ...d,
                  items: (d.items ?? []).map((x) => (x.id === it.id ? { ...x, done: !x.done } : x)),
                }))
              }
              className="accent-sky-400"
            />
            <span className={`truncate text-[11px] ${it.done ? "text-slate-500 line-through" : "text-slate-100"}`}>
              {it.text}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
