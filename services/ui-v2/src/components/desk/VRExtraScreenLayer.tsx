/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { SessionPanel } from "@/components/company/SessionPanel";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import type { TicketBoardRow } from "@/lib/session";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import {
  clampExtraScreen,
  getVisibleScreensForWorkspace,
  WORKSPACE_IDS,
  type ExtraScreenItem,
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
import {
  formatCountdown,
  formatElapsedCompact,
  type DeskTodoItem,
  type PriorityAlertItem,
} from "./vrDeskTools";

interface VRExtraScreenLayerProps {
  stageRef: React.RefObject<HTMLDivElement | null>;
  state: MultiScreenState;
  mainWindowRects?: SpatialRect[];
  snapEnabled: boolean;
  uiOpacity: number;
  orgId?: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  tickets: TicketBoardRow[];
  priorityQueue: PriorityAlertItem[];
  sentGateIds: Set<string>;
  gateDeliveries: Record<string, GateDeliveryState>;
  sessionToBotId: Map<string, string>;
  busyTaskId?: string | null;
  notes: string;
  onChangeNotes: (text: string) => void;
  timerSeconds: number;
  timerRunning: boolean;
  onToggleTimer: () => void;
  todos: DeskTodoItem[];
  onToggleTodo: (id: string) => void;
  onAddTodo: (text: string) => void;
  onChangeState: (updater: (prev: MultiScreenState) => MultiScreenState) => void;
  onResolveGate: (gate: PendingGate, resolution: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
  onOpenBotInCenter: (botId: string) => void;
  onDragStateChange: (active: boolean) => void;
}

function bgGlass(opacity: number): string {
  return `rgba(10, 15, 28, ${Math.min(0.97, opacity + 0.03).toFixed(2)})`;
}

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

export function VRExtraScreenLayer({
  stageRef,
  state,
  mainWindowRects = [],
  snapEnabled,
  uiOpacity,
  orgId,
  bots,
  gates,
  companyTasks,
  tickets,
  priorityQueue,
  sentGateIds,
  gateDeliveries,
  sessionToBotId,
  busyTaskId,
  notes,
  onChangeNotes,
  timerSeconds,
  timerRunning,
  onToggleTimer,
  todos,
  onToggleTodo,
  onAddTodo,
  onChangeState,
  onResolveGate,
  onTaskAction,
  onDispatchTask,
  onOpenTicket,
  onOpenBotInCenter,
  onDragStateChange,
}: VRExtraScreenLayerProps) {
  const screenRefs = useRef<Map<string, HTMLElement>>(new Map());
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
    stageW: number;
    stageH: number;
    el: HTMLElement | null;
  } | null>(null);
  const [dragging, setDragging] = useState(false);

  const visibleScreens = getVisibleScreensForWorkspace(state, state.activeWorkspace).filter((s) => !s.minimized);

  const bringToFront = (id: string) => {
    onChangeState((prev) => {
      const maxZ = prev.screens.reduce((acc, s) => Math.max(acc, s.z), 20);
      const target = prev.screens.find((s) => s.id === id);
      if (!target || target.z === maxZ) return prev;
      return {
        ...prev,
        screens: prev.screens.map((s) => (s.id === id ? { ...s, z: maxZ + 1 } : s)),
      };
    });
  };

  const startInteraction = (
    scr: ExtraScreenItem,
    mode: "drag" | "resize",
    edge: ResizeEdge,
    e: React.PointerEvent,
  ) => {
    if (scr.maximized) return;
    e.preventDefault();
    e.stopPropagation();
    try {
      (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    } catch {
      /* ignore synthetic pointer events */
    }
    bringToFront(scr.id);
    const stageRect = stageRef.current?.getBoundingClientRect();
    const stageW = stageRect?.width ?? 1360;
    const stageH = stageRect?.height ?? 700;
    const siblingRects: SpatialRect[] = visibleScreens
      .filter((s) => s.id !== scr.id && !s.maximized)
      .map((s) => ({ x: s.x, y: s.y, width: s.width, height: s.height }));
    const origin: SpatialRect = { x: scr.x, y: scr.y, width: scr.width, height: scr.height };
    const el = screenRefs.current.get(scr.id) ?? null;
    if (el) el.classList.add("is-interacting");
    stageRef.current?.classList.add("vr-spatial-stage-interacting");

    dragRef.current = {
      id: scr.id,
      mode,
      edge,
      startX: e.clientX,
      startY: e.clientY,
      origin,
      others: [...mainWindowRects, ...siblingRects],
      lastRect: origin,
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
              { snapEnabled, bypassSnap: altKey, minVisibleTop: 64 },
            )
          : computeSnappedResizeRect(
              ds.origin,
              dx,
              dy,
              ds.edge,
              ds.stageW,
              ds.stageH,
              ds.others,
              { snapEnabled, bypassSnap: altKey, minWidth: 280, minHeight: 220 },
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
        onChangeState((prev) => ({
          ...prev,
          screens: prev.screens.map((s) =>
            s.id === targetId ? clampExtraScreen({ ...s, ...finalRect }, stageW, stageH) : s,
          ),
        }));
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
  }, [dragging, onChangeState, onDragStateChange, snapEnabled, stageRef]);

  if (visibleScreens.length === 0) return null;

  return (
    <div className="pointer-events-none absolute inset-0 z-30" data-testid="vr-extra-screens-layer">
      <div ref={guideLayerRef} className="pointer-events-none absolute inset-0 z-40" />
      <div
        ref={hudRef}
        className="vr-snap-hud"
        style={{ opacity: 0, transition: "opacity 110ms ease" }}
      />
      {visibleScreens.map((scr) => {
        const bot = scr.kind === "bot" ? bots.find((b) => b.id === scr.botId) ?? bots[0] ?? null : null;
        return (
          <section
            key={scr.id}
            ref={(node) => {
              if (node) screenRefs.current.set(scr.id, node);
              else screenRefs.current.delete(scr.id);
            }}
            onPointerDown={() => bringToFront(scr.id)}
            style={
              scr.maximized
                ? {
                    background: bgGlass(uiOpacity),
                    left: 12,
                    top: 10,
                    right: 12,
                    bottom: 68,
                    zIndex: scr.z + 30,
                  }
                : {
                    background: bgGlass(uiOpacity),
                    left: scr.x,
                    top: scr.y,
                    width: scr.width,
                    height: scr.height,
                    zIndex: scr.z,
                  }
            }
            className="vr-spatial-window is-free pointer-events-auto overflow-hidden"
            aria-label={scr.title}
            data-testid={`vr-extra-screen-${scr.id}`}
          >
            {/* Header Drag Bar */}
            <div
              onPointerDown={(e) => {
                if ((e.target as HTMLElement).closest("button,select,input")) return;
                startInteraction(scr, "drag", "se", e);
              }}
              className="vr-window-drag-handle flex h-9 shrink-0 items-center justify-between gap-2 border-b border-slate-200/12 bg-white/[0.025] px-2.5"
            >
              <div className="flex min-w-0 items-center gap-1.5">
                {scr.kind === "bot" && (
                  <span className={`h-2 w-2 shrink-0 rounded-full ${statusDot(bot?.status ?? "idle")}`} />
                )}
                {scr.kind === "bot" && bots.length > 0 ? (
                  <select
                    value={bot?.id ?? ""}
                    onChange={(e) => {
                      const nextBot = bots.find((b) => b.id === e.target.value);
                      if (!nextBot) return;
                      onChangeState((prev) => ({
                        ...prev,
                        screens: prev.screens.map((s) =>
                          s.id === scr.id ? { ...s, botId: nextBot.id, title: nextBot.name } : s,
                        ),
                      }));
                    }}
                    className="max-w-[160px] truncate rounded border border-slate-200/10 bg-[#0f172a] px-1.5 py-0.5 text-[11px] font-semibold text-slate-100 outline-none"
                  >
                    {bots.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="truncate text-[11.5px] font-semibold text-slate-100">{scr.title}</span>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-0.5">
                {/* Quick move between Virtual Desktops 1 / 2 / 3 */}
                <select
                  aria-label="Chuyển màn sang không gian khác"
                  value={scr.workspaceId}
                  onChange={(e) =>
                    onChangeState((prev) => ({
                      ...prev,
                      screens: prev.screens.map((s) =>
                        s.id === scr.id ? { ...s, workspaceId: e.target.value as VirtualWorkspaceId } : s,
                      ),
                    }))
                  }
                  className="rounded border border-slate-200/10 bg-[#0f172a] px-1 py-0.5 text-[10px] text-slate-300 outline-none"
                  title="Chuyển sang Không gian 1 / 2 / 3"
                >
                  {WORKSPACE_IDS.map((wsId, idx) => (
                    <option key={wsId} value={wsId}>
                      {`KG ${idx + 1}`}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  title={scr.pinnedAcrossWorkspaces ? "Bỏ ghim xuyên không gian" : "Ghim hiện ở mọi không gian"}
                  onClick={() =>
                    onChangeState((prev) => ({
                      ...prev,
                      screens: prev.screens.map((s) =>
                        s.id === scr.id ? { ...s, pinnedAcrossWorkspaces: !s.pinnedAcrossWorkspaces } : s,
                      ),
                    }))
                  }
                  className={`rounded px-1.5 py-0.5 text-[10.5px] ${
                    scr.pinnedAcrossWorkspaces ? "bg-sky-500/25 text-sky-100" : "text-slate-400 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  {scr.pinnedAcrossWorkspaces ? "Ghim" : "○"}
                </button>
                <button
                  type="button"
                  title="Thu nhỏ xuống thanh dưới"
                  onClick={() =>
                    onChangeState((prev) => ({
                      ...prev,
                      screens: prev.screens.map((s) => (s.id === scr.id ? { ...s, minimized: true } : s)),
                    }))
                  }
                  className="rounded px-1.5 py-0.5 text-[12px] text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  −
                </button>
                <button
                  type="button"
                  title={scr.maximized ? "Khôi phục kích thước" : "Phóng to màn này"}
                  onClick={() =>
                    onChangeState((prev) => ({
                      ...prev,
                      screens: prev.screens.map((s) => (s.id === scr.id ? { ...s, maximized: !s.maximized } : s)),
                    }))
                  }
                  className="rounded px-1.5 py-0.5 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white"
                >
                  {scr.maximized ? "↙" : "⤢"}
                </button>
                <button
                  type="button"
                  title="Đóng màn này"
                  onClick={() =>
                    onChangeState((prev) => ({
                      ...prev,
                      screens: prev.screens.filter((s) => s.id !== scr.id),
                    }))
                  }
                  className="rounded px-1.5 py-0.5 text-[13px] text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                >
                  ×
                </button>
              </div>
            </div>

            {/* Live Screen Content */}
            <div className="min-h-0 flex-1 overflow-hidden">
              {scr.kind === "bot" && (
                bot ? (
                  <SessionPanel
                    bot={bot}
                    panelMode
                    paused={false}
                    orgId={orgId}
                    gates={gates.filter((g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === bot.id)}
                    unassignedGates={[]}
                    sentGateIds={sentGateIds}
                    gateDeliveries={gateDeliveries}
                    onResolveGate={onResolveGate}
                    onOpenTicket={onOpenTicket}
                    availableBots={bots}
                    onClose={() =>
                      onChangeState((prev) => ({
                        ...prev,
                        screens: prev.screens.filter((s) => s.id !== scr.id),
                      }))
                    }
                  />
                ) : (
                  <div className="flex h-full items-center justify-center p-4 text-center text-xs text-slate-400">
                    Chưa có agent nào để hiển thị trên màn này.
                  </div>
                )
              )}

              {scr.kind === "notes" && (
                <textarea
                  value={notes}
                  onChange={(e) => onChangeNotes(e.target.value)}
                  placeholder="Ghi chú nổi đồng bộ trực tiếp với bàn làm việc của bạn…"
                  className="h-full w-full resize-none bg-transparent p-3 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 outline-none"
                />
              )}

              {scr.kind === "inbox" && (
                <div className="flex h-full flex-col gap-2 overflow-y-auto p-2.5 text-xs">
                  {priorityQueue.length === 0 ? (
                    <div className="p-4 text-center text-slate-400">Hàng đợi ưu tiên trống.</div>
                  ) : (
                    priorityQueue.map((item) => (
                      <div key={item.id} className="flex flex-col gap-1.5 rounded-xl border border-slate-200/12 bg-white/[0.035] p-2.5">
                        <div className="flex items-center justify-between text-[10px] text-slate-400">
                          <span className="font-semibold text-slate-200">{item.severity.toUpperCase()}</span>
                          {item.ageMin !== null && <span>{`Chờ ${formatElapsedCompact(item.ageMin)}`}</span>}
                        </div>
                        <div className="font-medium text-slate-100">{item.title}</div>
                        {item.kind === "gate" && item.gate && (
                          <div className="flex gap-1.5">
                            <button
                              type="button"
                              onClick={() => void onResolveGate(item.gate!, "approve")}
                              className="rounded border border-emerald-400/40 bg-emerald-500/20 px-2 py-0.5 text-[10.5px] text-emerald-100"
                            >
                              Duyệt
                            </button>
                            <button
                              type="button"
                              onClick={() => void onResolveGate(item.gate!, "reject")}
                              className="rounded border border-rose-400/35 bg-rose-500/15 px-2 py-0.5 text-[10.5px] text-rose-100"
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

              {scr.kind === "tasks" && (
                <div className="flex h-full flex-col gap-1.5 overflow-y-auto p-2.5 text-xs">
                  {companyTasks.length === 0 ? (
                    <div className="p-4 text-center text-slate-400">Chưa có task nào.</div>
                  ) : (
                    companyTasks.slice(0, 30).map((tk) => {
                      const bucket = normalizeDeskTaskBucket(tk.status);
                      return (
                        <div key={tk.taskId} className="flex flex-col gap-1 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
                          <div className="font-medium text-slate-100">{tk.title || tk.taskId}</div>
                          <div className="flex items-center justify-between text-[10.5px] text-slate-400">
                            <span>{bucket}</span>
                            <span>{tk.botName}</span>
                          </div>
                          {onTaskAction && (bucket === "failed" || bucket === "queued") && (
                            <div className="flex gap-1 pt-0.5">
                              {bucket === "failed" && (
                                <button
                                  type="button"
                                  disabled={busyTaskId === tk.taskId}
                                  onClick={() => void onTaskAction("retry", tk)}
                                  className="rounded border border-slate-200/16 bg-white/8 px-2 py-0.5 text-[10.5px] text-slate-100"
                                >
                                  Thử lại
                                </button>
                              )}
                              {bucket === "queued" && (
                                <button
                                  type="button"
                                  disabled={busyTaskId === tk.taskId}
                                  onClick={() => void onTaskAction("force", tk)}
                                  className="rounded border border-sky-400/35 bg-sky-500/15 px-2 py-0.5 text-[10.5px] text-sky-100"
                                >
                                  Chạy ngay
                                </button>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              )}

              {scr.kind === "tickets" && (
                <div className="flex h-full flex-col gap-1.5 overflow-y-auto p-2.5 text-xs">
                  {tickets.length === 0 ? (
                    <div className="p-4 text-center text-slate-400">Chưa có ticket nào.</div>
                  ) : (
                    tickets.slice(0, 30).map((row) => {
                      const mappedBot = row.botId ? (sessionToBotId.get(row.botId) ?? row.botId) : null;
                      return (
                        <div key={row.id} className="flex flex-col gap-1 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
                          <div className="font-medium text-slate-100">{row.title || row.id}</div>
                          <div className="flex items-center justify-between text-[10.5px] text-slate-400">
                            <span>{row.status}</span>
                            <span>{row.botName}</span>
                          </div>
                          <div className="flex gap-1 pt-0.5">
                            <button
                              type="button"
                              onClick={() => onOpenTicket(row.id)}
                              className="rounded border border-sky-400/35 bg-sky-500/15 px-2 py-0.5 text-[10.5px] text-sky-100"
                            >
                              Mở Board
                            </button>
                            {mappedBot && (
                              <button
                                type="button"
                                onClick={() => onOpenBotInCenter(mappedBot)}
                                className="rounded border border-slate-200/14 px-2 py-0.5 text-[10.5px] text-slate-200"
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

              {scr.kind === "dispatch" && (
                <QuickDispatchMini bots={bots} onDispatchTask={onDispatchTask} />
              )}

              {scr.kind === "tools" && (
                <MiniFocusTools
                  timerSeconds={timerSeconds}
                  timerRunning={timerRunning}
                  onToggleTimer={onToggleTimer}
                  todos={todos}
                  onToggleTodo={onToggleTodo}
                  onAddTodo={onAddTodo}
                />
              )}
            </div>

            {!scr.maximized && (
              <>
                <div role="presentation" onPointerDown={(e) => startInteraction(scr, "resize", "e", e)} className="vr-resize-e" title="Kéo cạnh phải" />
                <div role="presentation" onPointerDown={(e) => startInteraction(scr, "resize", "w", e)} className="vr-resize-w" title="Kéo cạnh trái" />
                <div role="presentation" onPointerDown={(e) => startInteraction(scr, "resize", "s", e)} className="vr-resize-s" title="Kéo cạnh dưới" />
                <div role="presentation" onPointerDown={(e) => startInteraction(scr, "resize", "sw", e)} className="vr-resize-sw" title="Kéo góc trái dưới" />
                <div
                  role="presentation"
                  onPointerDown={(e) => startInteraction(scr, "resize", "se", e)}
                  className="vr-resize-handle"
                  title="Kéo để đổi cỡ (giữ Alt để tự do không bắt lưới)"
                />
              </>
            )}
          </section>
        );
      })}
    </div>
  );
}

function QuickDispatchMini({
  bots,
  onDispatchTask,
}: {
  bots: BotBubble[];
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
}) {
  const [botId, setBotId] = useState(bots[0]?.id ?? "");
  const [title, setTitle] = useState("");
  const [spec, setSpec] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const effectiveBot = botId || bots[0]?.id || "";
  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!spec.trim() || !effectiveBot || !onDispatchTask || busy) return;
    setBusy(true);
    setNote(null);
    try {
      await onDispatchTask({ title: title.trim() || undefined, spec: spec.trim(), botId: effectiveBot });
      setTitle("");
      setSpec("");
      setNote("Đã giao task mới.");
    } catch (err: unknown) {
      setNote(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="flex h-full flex-col gap-2 overflow-y-auto p-3 text-xs">
      <select
        value={effectiveBot}
        onChange={(e) => setBotId(e.target.value)}
        className="rounded-lg border border-slate-200/12 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
      >
        {bots.map((b) => (
          <option key={b.id} value={b.id}>
            {b.name}
          </option>
        ))}
      </select>
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="Tiêu đề ngắn…"
        className="rounded-lg border border-slate-200/12 bg-white/[0.04] px-2.5 py-1.5 text-slate-100 outline-none"
      />
      <textarea
        rows={5}
        value={spec}
        onChange={(e) => setSpec(e.target.value)}
        placeholder="Mô tả công việc cần giao…"
        className="flex-1 resize-none rounded-lg border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-slate-100 outline-none"
      />
      <button
        type="submit"
        disabled={busy || !spec.trim() || !effectiveBot || !onDispatchTask}
        className="rounded-lg border border-sky-400/50 bg-sky-500/22 py-1.5 font-semibold text-white hover:bg-sky-500/32 disabled:opacity-45"
      >
        {busy ? "Đang giao…" : "Giao task ngay"}
      </button>
      {note && <span className="text-[11px] text-sky-200">{note}</span>}
    </form>
  );
}

function MiniFocusTools({
  timerSeconds,
  timerRunning,
  onToggleTimer,
  todos,
  onToggleTodo,
  onAddTodo,
}: {
  timerSeconds: number;
  timerRunning: boolean;
  onToggleTimer: () => void;
  todos: DeskTodoItem[];
  onToggleTodo: (id: string) => void;
  onAddTodo: (text: string) => void;
}) {
  const [input, setInput] = useState("");
  return (
    <div className="flex h-full flex-col gap-2.5 overflow-y-auto p-3 text-xs">
      <div className="flex items-center justify-between rounded-xl border border-slate-200/10 bg-white/[0.035] px-3 py-2">
        <span className="font-mono text-lg font-semibold tabular-nums text-sky-200">{formatCountdown(timerSeconds)}</span>
        <button
          type="button"
          onClick={onToggleTimer}
          className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3 py-1 font-medium text-white hover:bg-sky-500/30"
        >
          {timerRunning ? "Tạm dừng" : "Bắt đầu"}
        </button>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const clean = input.trim();
          if (!clean) return;
          onAddTodo(clean);
          setInput("");
        }}
        className="flex gap-1.5"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Thêm việc nhanh…"
          className="min-w-0 flex-1 rounded-lg border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-slate-100 outline-none"
        />
        <button type="submit" className="rounded-lg border border-sky-400/40 bg-sky-500/18 px-2.5 py-1 text-white">
          +
        </button>
      </form>
      <ul className="flex flex-col gap-1">
        {todos.slice(0, 12).map((item) => (
          <li key={item.id} className="flex items-center gap-2 rounded-lg border border-white/6 bg-[#0c1324] px-2 py-1">
            <input type="checkbox" checked={item.done} onChange={() => onToggleTodo(item.id)} className="accent-sky-400" />
            <span className={`truncate ${item.done ? "text-slate-500 line-through" : "text-slate-100"}`}>{item.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
