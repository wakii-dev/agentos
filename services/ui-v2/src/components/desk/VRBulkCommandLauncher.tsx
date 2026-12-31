import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { isRiskyTerminalCommand } from "@/lib/devDesk";
import { t, useLocale } from "@/lib/i18n";
import { sendChat } from "@/lib/session";
import { BOT_DOMAINS_EVENT, planBatchAutoAssignment, rankBotsForTask, type BotAssignmentRecommendation } from "@/lib/taskAutoAssign";
import { bulkLauncherMsgs } from "./deskWidgetMessages";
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
  initialAutoPlanOpen?: boolean;
  onOpenWorkload?: () => void;
}

const PRESET_CHIPS: Array<{ id: BulkTargetPreset; msg: (typeof bulkLauncherMsgs)[keyof typeof bulkLauncherMsgs] }> = [
  { id: "all", msg: bulkLauncherMsgs.presetAll },
  { id: "working", msg: bulkLauncherMsgs.presetWorking },
  { id: "attention", msg: bulkLauncherMsgs.presetAttention },
  { id: "idle", msg: bulkLauncherMsgs.presetIdle },
  { id: "chat", msg: bulkLauncherMsgs.presetChat },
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
  initialAutoPlanOpen = false,
  onOpenWorkload,
}: VRBulkCommandLauncherProps) {
  useLocale();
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
  const [autoPlanOpen, setAutoPlanOpen] = useState(initialAutoPlanOpen);
  const [domainRevision, setDomainRevision] = useState(0);
  const [lastRun, setLastRun] = useState<BulkRunSummary | null>(null);

  useEffect(() => {
    if (initialAutoPlanOpen) setAutoPlanOpen(true);
  }, [initialAutoPlanOpen]);

  useEffect(() => {
    const sync = () => setDomainRevision((v) => v + 1);
    window.addEventListener(BOT_DOMAINS_EVENT, sync);
    return () => window.removeEventListener(BOT_DOMAINS_EVENT, sync);
  }, []);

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

  const taskRecommendations = useMemo(() => {
    if (mode !== "task" || bots.length === 0) return [];
    const title = taskTitle.trim();
    const spec = commandText.trim();
    if (!title && !spec) return [];
    void domainRevision;
    return rankBotsForTask({ title: title || spec.slice(0, 80), spec }, bots, companyTasks).slice(0, 3);
  }, [bots, commandText, companyTasks, domainRevision, mode, taskTitle]);

  const topRecommendedBot = taskRecommendations[0] ?? null;

  const batchAutoAssignPlan = useMemo(() => {
    void domainRevision;
    if (counts.queuedTasks.length === 0 || bots.length === 0) return [];
    return planBatchAutoAssignment(counts.queuedTasks, bots, companyTasks);
  }, [bots, companyTasks, counts.queuedTasks, domainRevision]);

  useEffect(() => {
    if (!open || (!autoPlanOpen && !confirmAction)) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      if (confirmAction) {
        setConfirmAction(null);
      } else if (autoPlanOpen) {
        setAutoPlanOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [autoPlanOpen, confirmAction, open]);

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
      t(bulkLauncherMsgs.actRetryLabel),
      counts.failedTasks,
      (task) => ({ id: task.taskId, label: task.title || task.taskId }),
      (task) => onTaskAction("retry", task),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(t(bulkLauncherMsgs.toastRetry, { ok: summary.succeeded, total: summary.total }));
  };

  const runForceQueued = async () => {
    if (busy || !onTaskAction || counts.queuedTasks.length === 0) return;
    setBusy(true);
    setConfirmAction(null);
    const summary = await executeBulkTargets(
      t(bulkLauncherMsgs.actForceLabel),
      counts.queuedTasks,
      (task) => ({ id: task.taskId, label: task.title || task.taskId }),
      (task) => onTaskAction("force", task),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(t(bulkLauncherMsgs.toastForce, { ok: summary.succeeded, total: summary.total }));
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
      t(bulkLauncherMsgs.actCancelLabel),
      counts.queuedTasks,
      (task) => ({ id: task.taskId, label: task.title || task.taskId }),
      (task) => onTaskAction("cancel", task),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(t(bulkLauncherMsgs.toastCancel, { ok: summary.succeeded, total: summary.total }));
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
      t(bulkLauncherMsgs.actApproveLabel),
      counts.pendingGates,
      (g) => ({ id: g.gateId, label: g.botName || g.question.slice(0, 32) || g.gateId }),
      (g) => onResolveGate(g, "approve"),
    );
    setLastRun(summary);
    setBusy(false);
    onAfterBulkAction(t(bulkLauncherMsgs.toastApprove, { ok: summary.succeeded, total: summary.total }));
  };

  const runApplyAutoAssignPlan = async () => {
    if (busy || !onTaskAction || batchAutoAssignPlan.length === 0) return;
    setBusy(true);
    setConfirmAction(null);
    const summary = await executeBulkTargets(
      t(bulkLauncherMsgs.actAutoAssignLabel),
      batchAutoAssignPlan,
      (item) => ({
        id: item.task.taskId,
        label: `${item.task.title || item.task.taskId} → ${item.recommendation.bot.name}`,
      }),
      (item) => onTaskAction("force", { ...item.task, botId: item.recommendation.bot.id }),
    );
    setLastRun(summary);
    setAutoPlanOpen(false);
    setBusy(false);
    onAfterBulkAction(t(bulkLauncherMsgs.toastAutoAssign, { ok: summary.succeeded, total: summary.total }));
  };

  const handleDispatchSingleRecommended = async (rec: BotAssignmentRecommendation) => {
    const rawText = commandText.trim();
    if (busy || !onDispatchTask || !rawText) return;
    setBusy(true);
    setConfirmAction(null);
    const baseTitle = taskTitle.trim();
    const summary = await executeBulkTargets(
      t(bulkLauncherMsgs.actTaskLabel),
      [rec.bot],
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
    onAfterBulkAction(t(bulkLauncherMsgs.toastTask, { ok: summary.succeeded, total: summary.total }));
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
        t(bulkLauncherMsgs.actChatLabel),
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
      onAfterBulkAction(t(bulkLauncherMsgs.toastChat, { ok: summary.succeeded, total: summary.total }));
      return;
    }

    if (!onDispatchTask) return;
    setBusy(true);
    setConfirmAction(null);
    const baseTitle = taskTitle.trim();
    const summary = await executeBulkTargets(
      t(bulkLauncherMsgs.actTaskLabel),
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
    onAfterBulkAction(t(bulkLauncherMsgs.toastTask, { ok: summary.succeeded, total: summary.total }));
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
          title={t(bulkLauncherMsgs.pillTitle)}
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
          <span>{t(bulkLauncherMsgs.pillLabel)}</span>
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
      aria-label={t(bulkLauncherMsgs.panelAria)}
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
              {t(bulkLauncherMsgs.heading)}
            </h2>
            <p className="truncate text-[10px] text-slate-400">
              {t(bulkLauncherMsgs.subheading, { total: bots.length, working: counts.workingBots.length })}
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
              title={t(bulkLauncherMsgs.resetPosTitle)}
              className="rounded px-1.5 py-0.5 text-[10px] text-slate-400 hover:bg-white/10 hover:text-slate-100"
            >
              {t(bulkLauncherMsgs.resetPos)}
            </button>
          )}
          <button
            type="button"
            data-no-drag
            onClick={onClose}
            aria-label={t(bulkLauncherMsgs.collapseAria)}
            className="rounded px-1.5 py-0.5 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
          >
            {"×"}
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3.5 text-xs">
        {/* Instant 1-click Bulk Operations Grid */}
        <div className="flex flex-col gap-1.5">
          <div className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">
            {t(bulkLauncherMsgs.oneClickTitle)}
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.failedTasks.length === 0}
              onClick={() => void runRetryFailed()}
              data-testid="vr-bulk-retry-failed"
              className="flex items-center justify-between rounded-xl border border-rose-400/30 bg-rose-500/12 px-2.5 py-2 text-left text-[11px] font-medium text-rose-100 hover:bg-rose-500/22 disabled:opacity-40"
            >
              <span>{t(bulkLauncherMsgs.retryFailed)}</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.failedTasks.length}</span>
            </button>
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.queuedTasks.length === 0}
              onClick={() => void runForceQueued()}
              data-testid="vr-bulk-force-queued"
              className="flex items-center justify-between rounded-xl border border-sky-400/30 bg-sky-500/12 px-2.5 py-2 text-left text-[11px] font-medium text-sky-100 hover:bg-sky-500/22 disabled:opacity-40"
            >
              <span>{t(bulkLauncherMsgs.forceQueued)}</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.queuedTasks.length}</span>
            </button>
            <button
              type="button"
              disabled={busy || counts.pendingGates.length === 0}
              onClick={() => void runApproveAllGates()}
              data-testid="vr-bulk-approve-gates"
              className="flex items-center justify-between rounded-xl border border-emerald-400/30 bg-emerald-500/12 px-2.5 py-2 text-left text-[11px] font-medium text-emerald-100 hover:bg-emerald-500/22 disabled:opacity-40"
            >
              <span>{t(bulkLauncherMsgs.approveAllGates)}</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.pendingGates.length}</span>
            </button>
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.queuedTasks.length === 0}
              onClick={() => void runCancelQueued()}
              data-testid="vr-bulk-cancel-queued"
              className="flex items-center justify-between rounded-xl border border-amber-400/28 bg-amber-500/10 px-2.5 py-2 text-left text-[11px] font-medium text-amber-100 hover:bg-amber-500/20 disabled:opacity-40"
            >
              <span>{t(bulkLauncherMsgs.cancelQueued)}</span>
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
              {t(bulkLauncherMsgs.spawnGrid)}
            </button>
            <button
              type="button"
              onClick={onStartQuickFocus}
              data-testid="vr-bulk-focus-sweep"
              className="rounded-xl border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-left text-[11px] font-medium text-slate-200 hover:border-sky-400/35 hover:bg-sky-500/12"
            >
              {t(bulkLauncherMsgs.focus25)}
            </button>
            <button
              type="button"
              disabled={busy || !onTaskAction || counts.queuedTasks.length === 0 || bots.length === 0}
              onClick={() => {
                setConfirmAction(null);
                setAutoPlanOpen((prev) => !prev);
              }}
              data-testid="vr-bulk-auto-assign-queued"
              className={`col-span-2 flex items-center justify-between rounded-xl border px-2.5 py-2 text-left text-[11px] font-medium disabled:opacity-40 ${
                autoPlanOpen
                  ? "border-cyan-300/60 bg-cyan-500/24 text-white"
                  : "border-cyan-400/35 bg-cyan-500/12 text-cyan-100 hover:bg-cyan-500/22"
              }`}
            >
              <span className="truncate">{t(bulkLauncherMsgs.autoAssignQueued)}</span>
              <span className="font-mono text-[10.5px] tabular-nums">{counts.queuedTasks.length}</span>
            </button>
          </div>

          {/* Smart Batch Auto-Assign Preview Plan */}
          {autoPlanOpen && (
            <div
              className="mt-1 flex flex-col gap-2 rounded-xl border border-cyan-400/35 bg-cyan-500/10 p-2.5"
              data-testid="vr-bulk-auto-plan"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10.5px] font-semibold text-cyan-100">
                  {t(bulkLauncherMsgs.autoPlanHeading, { n: batchAutoAssignPlan.length })}
                </span>
                <div className="flex items-center gap-1">
                  {onOpenWorkload && (
                    <button
                      type="button"
                      onClick={onOpenWorkload}
                      data-testid="vr-bulk-open-workload"
                      className="rounded border border-cyan-400/35 px-1.5 py-0.5 text-[10px] text-cyan-100 hover:bg-cyan-500/20"
                    >
                      {t(bulkLauncherMsgs.openWorkload)}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setAutoPlanOpen(false)}
                    data-testid="vr-bulk-auto-plan-close"
                    className="rounded px-1.5 py-0.5 text-[10px] text-cyan-200 hover:bg-white/10"
                  >
                    {t(bulkLauncherMsgs.autoPlanClose)}
                  </button>
                </div>
              </div>
              {batchAutoAssignPlan.length === 0 ? (
                <div className="text-[10.5px] text-slate-300">
                  {t(bulkLauncherMsgs.autoPlanEmpty)}
                </div>
              ) : (
                <>
                  <div className="flex max-h-36 flex-col gap-1.5 overflow-y-auto pr-0.5">
                    {batchAutoAssignPlan.map((item) => {
                      const rec = item.recommendation;
                      return (
                        <div
                          key={item.task.taskId}
                          className="rounded-lg border border-white/10 bg-black/25 px-2 py-1.5"
                          data-testid={`vr-bulk-plan-row-${item.task.taskId}`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="min-w-0 truncate text-[10.5px] font-medium text-slate-100">
                              {item.task.title || item.task.taskId}
                            </span>
                            <span className="shrink-0 font-mono text-[10px] font-semibold text-cyan-200">
                              {`→ ${rec.bot.name}`}
                            </span>
                          </div>
                          <div className="mt-0.5 flex items-center justify-between gap-2 text-[9.5px] text-slate-400">
                            <span className="truncate">{rec.reason}</span>
                            <span className="shrink-0 font-mono tabular-nums text-emerald-300">
                              {t(bulkLauncherMsgs.autoPlanMeta, {
                                score: rec.compositeScore,
                                exp: rec.expertiseScore,
                                load: rec.loadScore,
                              })}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  <div className="flex items-center justify-between gap-2 pt-0.5">
                    <span className="truncate text-[9.5px] text-cyan-200/80">
                      {t(bulkLauncherMsgs.recommendHint)}
                    </span>
                    <button
                      type="button"
                      disabled={busy || !onTaskAction}
                      onClick={() => void runApplyAutoAssignPlan()}
                      data-testid="vr-bulk-auto-plan-apply"
                      className="shrink-0 rounded-md border border-cyan-300/50 bg-cyan-500/30 px-2.5 py-1 text-[10.5px] font-semibold text-white hover:bg-cyan-500/45 disabled:opacity-40"
                    >
                      {t(bulkLauncherMsgs.autoPlanApply, { n: batchAutoAssignPlan.length })}
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {/* Inline Safety Confirmation Banner */}
          {(confirmAction === "approve_gates" || confirmAction === "cancel_queued") && (
            <div
              className="mt-1 flex items-center justify-between gap-2 rounded-xl border border-amber-400/40 bg-amber-500/15 px-3 py-2 text-[11px] text-amber-50"
              data-testid="vr-bulk-confirm-banner"
            >
              <span>
                {confirmAction === "approve_gates"
                  ? t(bulkLauncherMsgs.confirmApproveGates, { n: counts.pendingGates.length })
                  : t(bulkLauncherMsgs.confirmCancelQueued, { n: counts.queuedTasks.length })}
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
                  {t(bulkLauncherMsgs.confirmYes)}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmAction(null)}
                  className="rounded-md px-1.5 py-0.5 text-amber-200 hover:bg-white/10"
                >
                  {t(bulkLauncherMsgs.cancel)}
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Target Audience Selector + Bulk Command / Task Dispatcher */}
        <form onSubmit={(e) => void handleBulkSubmit(e)} className="flex flex-col gap-2.5 border-t border-slate-200/10 pt-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">
              {t(bulkLauncherMsgs.runHeading, { sel: effectiveSelectedBots.length, total: bots.length })}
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
                {t(bulkLauncherMsgs.modeChat)}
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
                {t(bulkLauncherMsgs.modeTask)}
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
                  {`${t(p.msg)} (${count})`}
                </button>
              );
            })}
          </div>

          {/* Individual Agent Toggle Chips */}
          {bots.length > 0 && (
            <div className="flex max-h-20 flex-wrap gap-1 overflow-y-auto pr-0.5">
              {bots.map((b) => {
                const checked = selectedIdSet.has(b.id);
                const isTopRec = mode === "task" && topRecommendedBot?.bot.id === b.id;
                return (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => toggleBotId(b.id)}
                    title={
                      isTopRec
                        ? t(bulkLauncherMsgs.recommendTopChipAria, { score: topRecommendedBot.compositeScore })
                        : undefined
                    }
                    className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10.5px] ${
                      checked
                        ? isTopRec
                          ? "border-emerald-400/55 bg-emerald-500/20 text-slate-100"
                          : "border-sky-400/45 bg-sky-500/18 text-slate-100"
                        : isTopRec
                          ? "border-emerald-400/35 text-emerald-200 hover:text-white"
                          : "border-white/10 text-slate-500 hover:text-slate-300"
                    }`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass(b.status)}`} />
                    {isTopRec && <span className="text-[9px] text-amber-300">{"★"}</span>}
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
              placeholder={t(bulkLauncherMsgs.taskTitlePh)}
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
                ? t(bulkLauncherMsgs.cmdChatPh)
                : t(bulkLauncherMsgs.cmdTaskPh)
            }
            data-testid="vr-bulk-command-input"
            className="resize-none rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-[11.5px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
          />

          {mode === "task" && taskRecommendations.length > 0 && (
            <div
              className="flex flex-col gap-1.5 rounded-xl border border-emerald-400/25 bg-emerald-500/8 p-2"
              data-testid="vr-bulk-smart-recommend"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold uppercase tracking-wide text-emerald-300">
                    {t(bulkLauncherMsgs.recommendTitle)}
                  </div>
                  <div className="truncate text-[9.5px] text-slate-400">
                    {t(bulkLauncherMsgs.recommendHint)}
                  </div>
                </div>
                {topRecommendedBot && (
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedIds([topRecommendedBot.bot.id]);
                      setConfirmAction(null);
                    }}
                    data-testid="vr-bulk-rec-auto-best"
                    className="shrink-0 rounded-md border border-emerald-400/45 bg-emerald-500/20 px-2 py-0.5 text-[9.5px] font-semibold text-emerald-100 hover:bg-emerald-500/32"
                  >
                    {t(bulkLauncherMsgs.recommendAutoPickBest)}
                  </button>
                )}
              </div>
              {taskRecommendations.map((rec, idx) => {
                const isOnlySelected =
                  effectiveSelectedBots.length === 1 && effectiveSelectedBots[0]?.id === rec.bot.id;
                const isBlocked = rec.bot.status === "blocked";
                return (
                  <div
                    key={rec.bot.id}
                    className="flex items-center justify-between gap-2 rounded-lg bg-white/[0.04] px-2 py-1.5"
                    data-testid={`vr-bulk-rec-${rec.bot.id}`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        {idx === 0 && <span className="text-[10px] text-amber-300">{"★"}</span>}
                        <span className="truncate text-[11px] font-semibold text-slate-100">
                          {rec.bot.name}
                        </span>
                        <span className="shrink-0 font-mono text-[10px] font-semibold tabular-nums text-emerald-300">
                          {t(bulkLauncherMsgs.recommendScore, { score: rec.compositeScore })}
                        </span>
                        {isBlocked && (
                          <span className="shrink-0 rounded bg-rose-500/20 px-1 py-0.5 text-[9px] font-medium text-rose-200">
                            {t(bulkLauncherMsgs.recommendBlocked)}
                          </span>
                        )}
                      </div>
                      <div className="truncate text-[9.5px] text-emerald-200/80 tabular-nums">
                        {t(bulkLauncherMsgs.recommendBreakdown, {
                          exp: rec.expertiseScore,
                          load: rec.loadScore,
                        })}
                      </div>
                      <div className="truncate text-[9.5px] text-slate-400">{rec.reason}</div>
                    </div>
                    <div className="flex shrink-0 flex-col gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedIds([rec.bot.id]);
                          setConfirmAction(null);
                        }}
                        data-testid={`vr-bulk-rec-pick-${rec.bot.id}`}
                        className={`rounded-md px-2 py-0.5 text-[10px] font-medium whitespace-nowrap ${
                          isOnlySelected
                            ? "bg-emerald-500/30 text-emerald-100"
                            : "border border-emerald-400/40 bg-emerald-500/15 text-emerald-100 hover:bg-emerald-500/25"
                        }`}
                      >
                        {t(isOnlySelected ? bulkLauncherMsgs.recommendSelected : bulkLauncherMsgs.recommendPick)}
                      </button>
                      {onDispatchTask && commandText.trim().length > 0 && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleDispatchSingleRecommended(rec)}
                          data-testid={`vr-bulk-rec-dispatch-${rec.bot.id}`}
                          className="rounded-md border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 text-[9.5px] font-semibold text-sky-100 whitespace-nowrap hover:bg-sky-500/30 disabled:opacity-40"
                        >
                          {t(bulkLauncherMsgs.recommendDispatchBest)}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {confirmAction === "risky_command" ? (
            <div
              className="flex items-center justify-between gap-2 rounded-lg border border-rose-400/45 bg-rose-500/18 px-2.5 py-1.5 text-[11px] text-rose-100"
              data-testid="vr-bulk-risky-confirm"
            >
              <span>{t(bulkLauncherMsgs.riskyBanner)}</span>
              <div className="flex items-center gap-1">
                <button
                  type="submit"
                  className="rounded bg-rose-500/40 px-2 py-0.5 font-semibold text-white hover:bg-rose-500/55"
                >
                  {t(bulkLauncherMsgs.riskyProceed)}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmAction(null)}
                  className="rounded px-1.5 py-0.5 text-rose-200 hover:bg-white/10"
                >
                  {t(bulkLauncherMsgs.cancel)}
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
                ? t(bulkLauncherMsgs.busySubmit)
                : mode === "chat"
                  ? t(bulkLauncherMsgs.submitChat, { n: effectiveSelectedBots.length })
                  : t(bulkLauncherMsgs.submitTask, { n: effectiveSelectedBots.length })}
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
                    {t(bulkLauncherMsgs.errItem, { label: item.label })}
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
