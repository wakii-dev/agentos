/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { isRiskyTerminalCommand } from "@/lib/devDesk";
import { sendChat } from "@/lib/session";
import { expandQuickPrompt, type DeskQuickPrompt } from "./vrDeskTools";
import {
  clampLauncherPosition,
  executeBulkTargets,
  filterBotsByPreset,
  loadLauncherPosition,
  saveLauncherPosition,
  summarizeBulkCounts,
  type BulkLauncherMode,
  type BulkLauncherPosition,
  type BulkRunSummary,
  type BulkTargetPreset,
} from "./vrBulkLauncher";

interface VRBulkCommandLauncherProps {
  open: boolean;
  onToggleOpen: () => void;
  onClose: () => void;
  userKey?: string | null;
  userName: string;
  uiOpacity: number;
  containerRef: React.RefObject<HTMLDivElement | null>;
  bots: BotBubble[];
  companyTasks: BotTask[];
  gates: PendingGate[];
  quickPrompts: DeskQuickPrompt[];
  onResolveGate: (gate: PendingGate, resolution: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
  onSpawnActiveBotGrid: (botIds: string[]) => void;
  onStartQuickFocus: () => void;
  onAfterBulkAction: (toastText: string) => void;
}

const PRESET_CHIPS: Array<{ id: BulkTargetPreset; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "working", label: "Đang chạy" },
  { id: "attention", label: "Cần xử lý" },
  { id: "idle", label: "Rảnh" },
  { id: "chat", label: "Chat" },
];

type PendingConfirmAction = "approve_gates" | "cancel_queued" | "risky_command" | null;

function statusDotClass(status: string): string {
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

export function VRBulkCommandLauncher({
  open,
  onToggleOpen,
  onClose,
  userKey,
  userName,
  uiOpacity,
  containerRef,
  bots,
  companyTasks,
  gates,
  quickPrompts,
  onResolveGate,
  onTaskAction,
  onDispatchTask,
  onSpawnActiveBotGrid,
  onStartQuickFocus,
  onAfterBulkAction,
}: VRBulkCommandLauncherProps) {
  const [pos, setPos] = useState<BulkLauncherPosition | null>(() => loadLauncherPosition(userKey));
  const [dragging, setDragging] = useState(false);
  const dragRef = useRef<{
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const [mode, setMode] = useState<BulkLauncherMode>("chat");
  const [preset, setPreset] = useState<BulkTargetPreset>("all");
  const [selectedIds, setSelectedIds] = useState<string[] | null>(null);
  const [taskTitle, setTaskTitle] = useState("");
  const [commandText, setCommandText] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState<PendingConfirmAction>(null);
  const [lastRun, setLastRun] = useState<BulkRunSummary | null>(null);

  const counts = useMemo(
    () => summarizeBulkCounts(companyTasks, gates, bots),
    [bots, companyTasks, gates],
  );

  const presetBots = useMemo(() => filterBotsByPreset(bots, preset), [bots, preset]);

  const effectiveSelectedBots = useMemo(() => {
    if (selectedIds === null) return presetBots;
    const set = new Set(selectedIds);
    return bots.filter((b) => set.has(b.id));
  }, [bots, presetBots, selectedIds]);

  const selectedIdSet = useMemo(
    () => new Set(effectiveSelectedBots.map((b) => b.id)),
    [effectiveSelectedBots],
  );

  // Clamp saved position on window resize or open/close size changes
  useEffect(() => {
    const syncBounds = () => {
      if (!pos) return;
      const stageRect = containerRef.current?.getBoundingClientRect();
      const panelRect = panelRef.current?.getBoundingClientRect();
      if (!stageRect) return;
      const pw = panelRect?.width ?? (open ? 420 : 172);
      const ph = panelRect?.height ?? (open ? 440 : 40);
      const clamped = clampLauncherPosition(pos, stageRect.width, stageRect.height, pw, ph);
      if (clamped.x !== pos.x || clamped.y !== pos.y) {
        setPos(clamped);
        saveLauncherPosition(userKey, clamped);
      }
    };
    window.addEventListener("resize", syncBounds);
    return () => window.removeEventListener("resize", syncBounds);
  }, [containerRef, open, pos, userKey]);

  const startDrag = (e: React.PointerEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).closest("button[data-no-drag],input,textarea,select")) return;
    const stageRect = containerRef.current?.getBoundingClientRect();
    const panelRect = panelRef.current?.getBoundingClientRect();
    if (!stageRect || !panelRect) return;
    try {
      e.currentTarget.setPointerCapture?.(e.pointerId);
    } catch {
      /* ignore synthetic pointer capture */
    }
    dragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      originX: panelRect.left - stageRect.left,
      originY: panelRect.top - stageRect.top,
      moved: false,
    };
    setDragging(true);
  };

  useEffect(() => {
    if (!dragging) return undefined;
    const onMove = (e: PointerEvent) => {
      const ds = dragRef.current;
      if (!ds) return;
      const dx = e.clientX - ds.startX;
      const dy = e.clientY - ds.startY;
      if (Math.abs(dx) > 4 || Math.abs(dy) > 4) ds.moved = true;
      const stageRect = containerRef.current?.getBoundingClientRect();
      const panelRect = panelRef.current?.getBoundingClientRect();
      const stageW = stageRect?.width ?? window.innerWidth;
      const stageH = stageRect?.height ?? window.innerHeight;
      const pw = panelRect?.width ?? (open ? 420 : 172);
      const ph = panelRect?.height ?? (open ? 440 : 40);
      setPos(clampLauncherPosition({ x: ds.originX + dx, y: ds.originY + dy }, stageW, stageH, pw, ph));
    };
    const onUp = () => {
      const wasMoved = dragRef.current?.moved ?? false;
      dragRef.current = null;
      setDragging(false);
      if (wasMoved) {
        setPos((latest) => {
          if (latest) saveLauncherPosition(userKey, latest);
          return latest;
        });
      }
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [containerRef, dragging, open, userKey]);

  const applyPreset = (nextPreset: BulkTargetPreset) => {
    setPreset(nextPreset);
    setSelectedIds(null);
    setConfirmAction(null);
  };

  const toggleBotId = (botId: string) => {
    setConfirmAction(null);
    setSelectedIds((prev) => {
      const current = prev ?? presetBots.map((b) => b.id);
      return current.includes(botId) ? current.filter((id) => id !== botId) : [...current, botId];
    });
  };

  const runRetryFailed = async () => {
    if (busy || !onTaskAction || counts.failedTasks.length === 0) return;
    setBusy(true);
    setConfirmAction(null);
    const summary = await executeBulkTargets(
      "Chạy lại task lỗi",
      counts.failedTasks,
      (t) => ({ id: t.taskId, label: t.title || t.taskId }),
      (t) => onTaskAction("retry", t),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(`Đã thử lại ${summary.succeeded}/${summary.total} task lỗi.`);
  };

  const runForceQueued = async () => {
    if (busy || !onTaskAction || counts.queuedTasks.length === 0) return;
    setBusy(true);
    setConfirmAction(null);
    const summary = await executeBulkTargets(
      "Chạy ngay hàng chờ",
      counts.queuedTasks,
      (t) => ({ id: t.taskId, label: t.title || t.taskId }),
      (t) => onTaskAction("force", t),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(`Đã kích hoạt ${summary.succeeded}/${summary.total} task chờ.`);
  };

  const runCancelQueued = async () => {
    if (busy || !onTaskAction || counts.queuedTasks.length === 0) return;
    if (confirmAction !== "cancel_queued") {
      setConfirmAction("cancel_queued");
      return;
    }
    setBusy(true);
    setConfirmAction(null);
    const summary = await executeBulkTargets(
      "Hủy task hàng chờ",
      counts.queuedTasks,
      (t) => ({ id: t.taskId, label: t.title || t.taskId }),
      (t) => onTaskAction("cancel", t),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(`Đã hủy ${summary.succeeded}/${summary.total} task chờ.`);
  };

  const runApproveAllGates = async () => {
    if (busy || counts.pendingGates.length === 0) return;
    if (confirmAction !== "approve_gates") {
      setConfirmAction("approve_gates");
      return;
    }
    setBusy(true);
    setConfirmAction(null);
    const summary = await executeBulkTargets(
      "Duyệt nhanh Gate",
      counts.pendingGates,
      (g) => ({ id: g.gateId, label: g.botName || g.question.slice(0, 32) || g.gateId }),
      (g) => onResolveGate(g, "approve"),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(`Đã duyệt ${summary.succeeded}/${summary.total} gate chờ.`);
  };

  const handleBulkSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const rawText = commandText.trim();
    if (!rawText || effectiveSelectedBots.length === 0 || busy) return;

    if (mode === "chat") {
      const hitsTerminal = effectiveSelectedBots.some((b) => b.kind === "terminal");
      if (hitsTerminal && isRiskyTerminalCommand(rawText).risky && confirmAction !== "risky_command") {
        setConfirmAction("risky_command");
        return;
      }
      setBusy(true);
      setConfirmAction(null);
      const summary = await executeBulkTargets(
        "Gửi lệnh hàng loạt",
        effectiveSelectedBots,
        (b) => ({ id: b.id, label: b.name }),
        async (b) => {
          const sid = b.sessions?.[0]?.sessionId ?? b.id;
          const expanded = expandQuickPrompt(rawText, {
            botName: b.name,
            taskTitle: b.activeTask?.title,
            userName,
          });
          await sendChat(sid, expanded);
        },
      );
      setLastRun(summary);
      setBusy(false);
      if (summary.succeeded > 0) setCommandText("");
      onAfterBulkAction(`Đã gửi lệnh tới ${summary.succeeded}/${summary.total} agent.`);
      return;
    }

    if (!onDispatchTask) return;
    setBusy(true);
    setConfirmAction(null);
    const baseTitle = taskTitle.trim();
    const summary = await executeBulkTargets(
      "Giao task hàng loạt",
      effectiveSelectedBots,
      (b) => ({ id: b.id, label: b.name }),
      async (b) => {
        const expanded = expandQuickPrompt(rawText, {
          botName: b.name,
          taskTitle: b.activeTask?.title,
          userName,
        });
        await onDispatchTask({
          title: baseTitle ? `${baseTitle} (${b.name})` : undefined,
          spec: expanded,
          botId: b.id,
        });
      },
    );
    setLastRun(summary);
    setBusy(false);
    if (summary.succeeded > 0) {
      setTaskTitle("");
      setCommandText("");
    }
    onAfterBulkAction(`Đã giao task tới ${summary.succeeded}/${summary.total} agent.`);
  };

  const bgPanel = `rgba(9, 14, 27, ${Math.min(0.97, uiOpacity + 0.04).toFixed(2)})`;
  const stylePos: React.CSSProperties = pos
    ? { left: pos.x, top: pos.y, background: bgPanel }
    : { right: 20, bottom: 78, background: bgPanel };

  if (!open) {
    return (
      <div
        ref={panelRef}
        style={stylePos}
        onPointerDown={startDrag}
        className="fixed z-40 flex cursor-grab items-center gap-2 rounded-full border border-sky-400/40 px-3.5 py-2 shadow-2xl active:cursor-grabbing"
        data-testid="vr-bulk-launcher-pill"
      >
        <button
          type="button"
          data-no-drag
          onClick={onToggleOpen}
          title="Mở bảng thực thi lệnh nhanh hàng loạt (Alt+B)"
          className="flex items-center gap-2 text-xs font-semibold text-slate-100 hover:text-white"
        >
          <svg
            aria-hidden="true"
            viewBox="0 0 16 16"
            className="h-3.5 w-3.5 text-sky-300"
            fill="currentColor"
          >
            <path d="M9.4 1.2 3.2 9h4.1l-.7 5.8L12.8 7H8.7l.7-5.8Z" />
          </svg>
          <span>Lệnh nhanh</span>
          {counts.actionableTotal > 0 && (
            <span
              className="rounded-full bg-amber-500/25 px-1.5 py-0.5 font-mono text-[10px] font-bold tabular-nums text-amber-200"
              data-testid="vr-bulk-launcher-badge"
            >
              {counts.actionableTotal}
            </span>
          )}
        </button>
      </div>
    );
  }

  const failedResultItems = lastRun?.items.filter((i) => !i.ok) ?? [];

  return (
    <section
      ref={panelRef}
      style={{ ...stylePos, width: "min(430px, calc(100vw - 24px))", maxHeight: "min(620px, calc(100vh - 96px))" }}
      className="fixed z-40 flex flex-col overflow-hidden rounded-2xl border border-sky-400/35 shadow-2xl"
      aria-label="Bảng thực thi lệnh nhanh hàng loạt cho AI agent"
      data-testid="vr-bulk-launcher-panel"
    >
      {/* Draggable header */}
      <div
        onPointerDown={startDrag}
        className="flex shrink-0 cursor-grab items-center justify-between gap-2 border-b border-slate-200/12 bg-white/[0.03] px-3.5 py-2.5 active:cursor-grabbing"
      >
        <div className="flex min-w-0 items-center gap-2">
          <svg
            aria-hidden="true"
            viewBox="0 0 16 16"
            className="h-4 w-4 shrink-0 text-sky-300"
            fill="currentColor"
          >
            <path d="M9.4 1.2 3.2 9h4.1l-.7 5.8L12.8 7H8.7l.7-5.8Z" />
          </svg>
          <div className="min-w-0">
            <h2 className="truncate text-[12.5px] font-semibold text-slate-100">
              Thực thi nhanh hàng loạt
            </h2>
            <p className="truncate text-[10px] text-slate-400">
              {`${bots.length} agent · ${counts.workingBots.length} đang chạy · Kéo thả để di chuyển (Alt+B)`}
            </p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {pos && (
            <button
              type="button"
              data-no-drag
              onClick={() => {
                setPos(null);
                saveLauncherPosition(userKey, null);
              }}
              title="Đặt lại góc mặc định"
              className="rounded px-1.5 py-0.5 text-[10px] text-slate-400 hover:bg-white/10 hover:text-slate-100"
            >
              Đặt lại
            </button>
          )}
          <button
            type="button"
            data-no-drag
            onClick={onClose}
            aria-label="Thu gọn bảng lệnh nhanh"
            className="rounded px-1.5 py-0.5 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
          >
            ×
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3.5 text-xs">
        {/* Instant 1-click Bulk Operations Grid */}
        <div className="flex flex-col gap-1.5">
          <div className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">
            Thao tác 1 chạm
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.failedTasks.length === 0}
              onClick={() => void runRetryFailed()}
              data-testid="vr-bulk-retry-failed"
              className="flex items-center justify-between rounded-xl border border-rose-400/30 bg-rose-500/12 px-2.5 py-2 text-left text-[11px] font-medium text-rose-100 hover:bg-rose-500/22 disabled:opacity-40"
            >
              <span>Chạy lại task lỗi</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.failedTasks.length}</span>
            </button>
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.queuedTasks.length === 0}
              onClick={() => void runForceQueued()}
              data-testid="vr-bulk-force-queued"
              className="flex items-center justify-between rounded-xl border border-sky-400/30 bg-sky-500/12 px-2.5 py-2 text-left text-[11px] font-medium text-sky-100 hover:bg-sky-500/22 disabled:opacity-40"
            >
              <span>Chạy hàng chờ</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.queuedTasks.length}</span>
            </button>
            <button
              type="button"
              disabled={busy || counts.pendingGates.length === 0}
              onClick={() => void runApproveAllGates()}
              data-testid="vr-bulk-approve-gates"
              className="flex items-center justify-between rounded-xl border border-emerald-400/30 bg-emerald-500/12 px-2.5 py-2 text-left text-[11px] font-medium text-emerald-100 hover:bg-emerald-500/22 disabled:opacity-40"
            >
              <span>Duyệt hết Gate</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.pendingGates.length}</span>
            </button>
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.queuedTasks.length === 0}
              onClick={() => void runCancelQueued()}
              data-testid="vr-bulk-cancel-queued"
              className="flex items-center justify-between rounded-xl border border-amber-400/28 bg-amber-500/10 px-2.5 py-2 text-left text-[11px] font-medium text-amber-100 hover:bg-amber-500/20 disabled:opacity-40"
            >
              <span>Hủy hàng chờ</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.queuedTasks.length}</span>
            </button>
            <button
              type="button"
              disabled={bots.length === 0}
              onClick={() => {
                const targetIds =
                  counts.attentionBots.length > 0
                    ? counts.attentionBots.map((b) => b.id)
                    : counts.workingBots.length > 0
                      ? counts.workingBots.map((b) => b.id)
                      : bots.slice(0, 4).map((b) => b.id);
                onSpawnActiveBotGrid(targetIds.slice(0, 6));
                onClose();
              }}
              data-testid="vr-bulk-spawn-grid"
              className="rounded-xl border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-left text-[11px] font-medium text-slate-200 hover:border-sky-400/35 hover:bg-sky-500/12 disabled:opacity-40"
            >
              Mở lưới màn Agent
            </button>
            <button
              type="button"
              onClick={onStartQuickFocus}
              data-testid="vr-bulk-focus-sweep"
              className="rounded-xl border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-left text-[11px] font-medium text-slate-200 hover:border-sky-400/35 hover:bg-sky-500/12"
            >
              Tập trung 25p + Im lặng
            </button>
          </div>

          {/* Inline Safety Confirmation Banner */}
          {(confirmAction === "approve_gates" || confirmAction === "cancel_queued") && (
            <div
              className="mt-1 flex items-center justify-between gap-2 rounded-xl border border-amber-400/40 bg-amber-500/15 px-3 py-2 text-[11px] text-amber-50"
              data-testid="vr-bulk-confirm-banner"
            >
              <span>
                {confirmAction === "approve_gates"
                  ? `Xác nhận duyệt cả ${counts.pendingGates.length} gate đang chờ?`
                  : `Xác nhận hủy cả ${counts.queuedTasks.length} task trong hàng chờ?`}
              </span>
              <div className="flex shrink-0 items-center gap-1">
                <button
                  type="button"
                  onClick={() =>
                    void (confirmAction === "approve_gates" ? runApproveAllGates() : runCancelQueued())
                  }
                  className="rounded-md bg-amber-500/35 px-2 py-0.5 font-semibold text-white hover:bg-amber-500/50"
                  data-testid="vr-bulk-confirm-yes"
                >
                  Xác nhận
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmAction(null)}
                  className="rounded-md px-1.5 py-0.5 text-amber-200 hover:bg-white/10"
                >
                  Hủy
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Target Audience Selector + Bulk Command / Task Dispatcher */}
        <form onSubmit={(e) => void handleBulkSubmit(e)} className="flex flex-col gap-2.5 border-t border-slate-200/10 pt-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">
              {`Chạy lệnh / task (${effectiveSelectedBots.length}/${bots.length})`}
            </span>
            <div className="flex rounded-lg border border-slate-200/12 bg-white/[0.03] p-0.5 text-[10.5px]">
              <button
                type="button"
                onClick={() => {
                  setMode("chat");
                  setConfirmAction(null);
                }}
                data-testid="vr-bulk-mode-chat"
                className={`rounded-md px-2 py-0.5 font-medium ${
                  mode === "chat" ? "bg-sky-500/30 text-white" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Gửi lệnh
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("task");
                  setConfirmAction(null);
                }}
                data-testid="vr-bulk-mode-task"
                className={`rounded-md px-2 py-0.5 font-medium ${
                  mode === "task" ? "bg-sky-500/30 text-white" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Giao task
              </button>
            </div>
          </div>

          {/* Filter Preset Chips */}
          <div className="flex flex-wrap gap-1">
            {PRESET_CHIPS.map((p) => {
              const count = filterBotsByPreset(bots, p.id).length;
              const active = preset === p.id && selectedIds === null;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => applyPreset(p.id)}
                  className={`rounded-md border px-2 py-0.5 text-[10.5px] ${
                    active
                      ? "border-sky-400/50 bg-sky-500/20 text-white"
                      : "border-slate-200/10 bg-white/[0.03] text-slate-300 hover:bg-white/10"
                  }`}
                >
                  {`${p.label} (${count})`}
                </button>
              );
            })}
          </div>

          {/* Individual Agent Toggle Chips */}
          {bots.length > 0 && (
            <div className="flex max-h-20 flex-wrap gap-1 overflow-y-auto pr-0.5">
              {bots.map((b) => {
                const checked = selectedIdSet.has(b.id);
                return (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => toggleBotId(b.id)}
                    className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10.5px] ${
                      checked
                        ? "border-sky-400/45 bg-sky-500/18 text-slate-100"
                        : "border-white/10 text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass(b.status)}`} />
                    <span className="max-w-[100px] truncate">{b.name}</span>
                  </button>
                );
              })}
            </div>
          )}

          {/* Quick Prompt Library Shortcuts */}
          {quickPrompts.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {quickPrompts.slice(0, 6).map((qp) => (
                <button
                  key={qp.id}
                  type="button"
                  onClick={() => {
                    setCommandText(qp.prompt);
                    setConfirmAction(null);
                  }}
                  className="rounded-md border border-slate-200/12 bg-white/[0.04] px-2 py-0.5 text-[10px] text-sky-200 hover:border-sky-400/40 hover:bg-sky-500/14"
                  title={qp.prompt}
                >
                  {qp.label}
                </button>
              ))}
            </div>
          )}

          {mode === "task" && (
            <input
              value={taskTitle}
              onChange={(e) => setTaskTitle(e.target.value)}
              placeholder="Tiêu đề chung (tự gắn tên từng agent)…"
              className="rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-[11.5px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
            />
          )}

          <textarea
            rows={2}
            value={commandText}
            onChange={(e) => {
              setCommandText(e.target.value);
              if (confirmAction === "risky_command") setConfirmAction(null);
            }}
            placeholder={
              mode === "chat"
                ? "Nhập lệnh gửi đồng thời (hỗ trợ {bot}, {task}, {date})…"
                : "Mô tả task giao đồng thời tới các agent đã chọn…"
            }
            data-testid="vr-bulk-command-input"
            className="resize-none rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-[11.5px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
          />

          {confirmAction === "risky_command" ? (
            <div
              className="flex items-center justify-between gap-2 rounded-lg border border-rose-400/45 bg-rose-500/18 px-2.5 py-1.5 text-[11px] text-rose-100"
              data-testid="vr-bulk-risky-confirm"
            >
              <span>Lệnh rủi ro tới terminal agent!</span>
              <div className="flex items-center gap-1">
                <button
                  type="submit"
                  className="rounded bg-rose-500/40 px-2 py-0.5 font-semibold text-white hover:bg-rose-500/55"
                >
                  Vẫn chạy
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmAction(null)}
                  className="rounded px-1.5 py-0.5 text-rose-200 hover:bg-white/10"
                >
                  Hủy
                </button>
              </div>
            </div>
          ) : (
            <button
              type="submit"
              disabled={
                busy ||
                !commandText.trim() ||
                effectiveSelectedBots.length === 0 ||
                (mode === "task" && !onDispatchTask)
              }
              data-testid="vr-bulk-submit"
              className="rounded-xl border border-sky-400/55 bg-sky-500/24 py-2 text-[11.5px] font-semibold text-white hover:bg-sky-500/34 disabled:opacity-40"
            >
              {busy
                ? "Đang thực thi đồng loạt…"
                : mode === "chat"
                  ? `Thực thi ngay (${effectiveSelectedBots.length} agent)`
                  : `Giao task ngay (${effectiveSelectedBots.length} agent)`}
            </button>
          )}
        </form>

        {/* Execution Summary Log */}
        {lastRun && (
          <div
            className="flex flex-col gap-1.5 rounded-xl border border-slate-200/12 bg-white/[0.03] p-2.5 text-[10.5px]"
            data-testid="vr-bulk-result"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-100">
                {`${lastRun.actionLabel} · ${lastRun.succeeded}/${lastRun.total}`}
              </span>
              <span className="font-mono text-slate-400">{lastRun.timestamp}</span>
            </div>
            {failedResultItems.length > 0 && (
              <div className="flex flex-wrap gap-1 text-rose-200">
                {failedResultItems.slice(0, 4).map((item) => (
                  <span key={item.id} className="rounded bg-rose-500/15 px-1.5 py-0.5">
                    {`Lỗi: ${item.label}`}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
