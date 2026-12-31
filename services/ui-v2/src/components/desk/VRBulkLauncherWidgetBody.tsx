/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState, type FormEvent } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import {
  executeBulkTargets,
  filterBotsByPreset,
  summarizeBulkCounts,
  type BulkRunSummary,
  type BulkTargetPreset,
} from "./vrBulkLauncher";
import { planBatchAutoAssignment } from "@/lib/taskAutoAssign";

interface VRBulkLauncherWidgetBodyProps {
  bots: BotBubble[];
  companyTasks: BotTask[];
  gates: PendingGate[];
  onResolveGate: (gate: PendingGate, resolution: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "cancel" | "force", task: BotTask) => Promise<void>;
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
  onSpawnActiveBotGrid?: (botIds: string[]) => void;
  onStartQuickFocus?: () => void;
  onOpenFullLauncher?: () => void;
  onAfterBulkAction?: (msg: string) => void;
}

const PRESETS: Array<{ id: BulkTargetPreset; label: string }> = [
  { id: "all", label: "All" },
  { id: "working", label: "Working" },
  { id: "attention", label: "Alert" },
  { id: "idle", label: "Idle" },
];

export function VRBulkLauncherWidgetBody({
  bots,
  companyTasks,
  gates,
  onResolveGate,
  onTaskAction,
  onDispatchTask,
  onSpawnActiveBotGrid,
  onStartQuickFocus,
  onOpenFullLauncher,
  onAfterBulkAction,
}: VRBulkLauncherWidgetBodyProps) {
  const [preset, setPreset] = useState<BulkTargetPreset>("all");
  const [command, setCommand] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState<"reject_gates" | "cancel_queued" | null>(null);
  const [lastSummary, setLastSummary] = useState<BulkRunSummary | null>(null);

  const counts = summarizeBulkCounts(companyTasks, gates, bots);
  const targets = filterBotsByPreset(bots, preset);

  const finalize = (summary: BulkRunSummary) => {
    setLastSummary(summary);
    setConfirmAction(null);
    onAfterBulkAction?.(
      `${summary.actionLabel}: ${summary.succeeded}/${summary.total} OK${
        summary.failed > 0 ? ` · ${summary.failed} err` : ""
      }`,
    );
  };

  const runApproveAllGates = async () => {
    if (busy || counts.pendingGates.length === 0) return;
    setBusy(true);
    try {
      const summary = await executeBulkTargets(
        "Approve gates",
        counts.pendingGates,
        (g) => ({ id: g.gateId, label: g.question || g.gateId }),
        async (g) => {
          await onResolveGate(g, "approve");
        },
      );
      finalize(summary);
    } finally {
      setBusy(false);
    }
  };

  const runRejectAllGates = async () => {
    if (busy || counts.pendingGates.length === 0) return;
    if (confirmAction !== "reject_gates") {
      setConfirmAction("reject_gates");
      return;
    }
    setBusy(true);
    try {
      const summary = await executeBulkTargets(
        "Reject gates",
        counts.pendingGates,
        (g) => ({ id: g.gateId, label: g.question || g.gateId }),
        async (g) => {
          await onResolveGate(g, "reject");
        },
      );
      finalize(summary);
    } finally {
      setBusy(false);
    }
  };

  const runRerunFailed = async () => {
    if (busy || !onTaskAction || counts.failedTasks.length === 0) return;
    setBusy(true);
    try {
      const summary = await executeBulkTargets(
        "Re-run failed",
        counts.failedTasks,
        (t) => ({ id: t.taskId, label: t.title || t.taskId }),
        async (t) => {
          await onTaskAction("retry", t);
        },
      );
      finalize(summary);
    } finally {
      setBusy(false);
    }
  };

  const runCancelQueued = async () => {
    if (busy || !onTaskAction || counts.queuedTasks.length === 0) return;
    if (confirmAction !== "cancel_queued") {
      setConfirmAction("cancel_queued");
      return;
    }
    setBusy(true);
    try {
      const summary = await executeBulkTargets(
        "Cancel queued",
        counts.queuedTasks,
        (t) => ({ id: t.taskId, label: t.title || t.taskId }),
        async (t) => {
          await onTaskAction("cancel", t);
        },
      );
      finalize(summary);
    } finally {
      setBusy(false);
    }
  };

  const runAutoAssignQueued = async () => {
    if (busy || !onTaskAction || counts.queuedTasks.length === 0 || bots.length === 0) return;
    setBusy(true);
    try {
      const plan = planBatchAutoAssignment(counts.queuedTasks, bots, companyTasks);
      const summary = await executeBulkTargets(
        "Phân công bot",
        plan,
        (p) => ({
          id: p.task.taskId,
          label: `${p.task.title || p.task.taskId} → ${p.recommendation.bot.name}`,
        }),
        async (p) => {
          await onTaskAction("force", { ...p.task, botId: p.recommendation.bot.id });
        },
      );
      finalize(summary);
    } finally {
      setBusy(false);
    }
  };

  const handleDispatch = async (e: FormEvent) => {
    e.preventDefault();
    const prompt = command.trim();
    if (busy || !prompt || !onDispatchTask || targets.length === 0) return;
    setBusy(true);
    try {
      const summary = await executeBulkTargets(
        `Dispatch (${preset})`,
        targets,
        (b) => ({ id: b.id, label: b.name }),
        async (b) => {
          await onDispatchTask({ botId: b.id, spec: prompt, title: prompt.slice(0, 60) });
        },
      );
      setCommand("");
      finalize(summary);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-2" data-testid="bulk-launcher-widget-body">
      {/* Compact Live Counters */}
      <div className="grid shrink-0 grid-cols-4 gap-1 text-center font-mono tabular-nums">
        <div className="rounded-lg border border-white/8 bg-white/[0.03] px-1 py-1">
          <div className={`text-[12px] font-bold ${counts.pendingGates.length > 0 ? "text-amber-300" : "text-slate-200"}`}>
            {counts.pendingGates.length}
          </div>
          <div className="text-[8.5px] uppercase text-slate-400">Gates</div>
        </div>
        <div className="rounded-lg border border-white/8 bg-white/[0.03] px-1 py-1">
          <div className={`text-[12px] font-bold ${counts.failedTasks.length > 0 ? "text-rose-300" : "text-slate-200"}`}>
            {counts.failedTasks.length}
          </div>
          <div className="text-[8.5px] uppercase text-slate-400">Failed</div>
        </div>
        <div className="rounded-lg border border-white/8 bg-white/[0.03] px-1 py-1">
          <div className="text-[12px] font-bold text-sky-300">{counts.queuedTasks.length}</div>
          <div className="text-[8.5px] uppercase text-slate-400">Queued</div>
        </div>
        <div className="rounded-lg border border-white/8 bg-white/[0.03] px-1 py-1">
          <div className="text-[12px] font-bold text-emerald-300">{counts.workingBots.length}</div>
          <div className="text-[8.5px] uppercase text-slate-400">Active</div>
        </div>
      </div>

      {/* Quick Bulk Actions Grid */}
      <div className="grid shrink-0 grid-cols-2 gap-1.5 text-[10.5px]">
        <button
          type="button"
          disabled={busy || counts.pendingGates.length === 0}
          onClick={() => void runApproveAllGates()}
          data-testid="bulk-widget-approve-gates"
          className="rounded-lg border border-emerald-400/35 bg-emerald-500/15 px-2 py-1.5 font-medium text-emerald-100 hover:bg-emerald-500/25 disabled:opacity-40"
        >
          {`Approve gates (${counts.pendingGates.length})`}
        </button>
        <button
          type="button"
          disabled={busy || counts.pendingGates.length === 0}
          onClick={() => void runRejectAllGates()}
          data-testid="bulk-widget-reject-gates"
          className={`rounded-lg border px-2 py-1.5 font-medium disabled:opacity-40 ${
            confirmAction === "reject_gates"
              ? "border-rose-400 bg-rose-500/35 text-white"
              : "border-rose-400/30 bg-rose-500/12 text-rose-100 hover:bg-rose-500/22"
          }`}
        >
          {confirmAction === "reject_gates"
            ? "Confirm reject?"
            : `Reject gates (${counts.pendingGates.length})`}
        </button>
        <button
          type="button"
          disabled={busy || !onTaskAction || counts.failedTasks.length === 0}
          onClick={() => void runRerunFailed()}
          data-testid="bulk-widget-rerun-failed"
          className="rounded-lg border border-amber-400/35 bg-amber-500/15 px-2 py-1.5 font-medium text-amber-100 hover:bg-amber-500/25 disabled:opacity-40"
        >
          {`Re-run failed (${counts.failedTasks.length})`}
        </button>
        <button
          type="button"
          disabled={busy || !onTaskAction || counts.queuedTasks.length === 0}
          onClick={() => void runCancelQueued()}
          data-testid="bulk-widget-cancel-queued"
          className={`rounded-lg border px-2 py-1.5 font-medium disabled:opacity-40 ${
            confirmAction === "cancel_queued"
              ? "border-rose-400 bg-rose-500/35 text-white"
              : "border-white/12 bg-white/[0.05] text-slate-200 hover:bg-white/12"
          }`}
        >
          {confirmAction === "cancel_queued"
            ? "Confirm cancel?"
            : `Cancel queue (${counts.queuedTasks.length})`}
        </button>
        <button
          type="button"
          disabled={busy || !onTaskAction || counts.queuedTasks.length === 0 || bots.length === 0}
          onClick={() => void runAutoAssignQueued()}
          data-testid="bulk-widget-auto-assign"
          className="rounded-lg border border-cyan-400/40 bg-cyan-500/18 px-2 py-1.5 font-medium text-cyan-100 hover:bg-cyan-500/28 disabled:opacity-40"
        >
          {`⚡ Phân công bot (${counts.queuedTasks.length})`}
        </button>
      </div>

      {/* Bulk Dispatch Form */}
      <form
        onSubmit={(e) => void handleDispatch(e)}
        className="flex shrink-0 flex-col gap-1.5 rounded-xl border border-white/10 bg-black/25 p-2"
      >
        <div className="flex items-center justify-between gap-1">
          <div className="flex items-center gap-0.5">
            {PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPreset(p.id)}
                data-testid={`bulk-widget-preset-${p.id}`}
                className={`rounded px-1.5 py-0.5 text-[9.5px] font-medium ${
                  preset === p.id
                    ? "bg-sky-500/25 text-sky-100"
                    : "text-slate-400 hover:bg-white/10 hover:text-white"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
          <span className="font-mono text-[9.5px] tabular-nums text-slate-400">{`${targets.length} bots`}</span>
        </div>
        <div className="flex gap-1">
          <input
            type="text"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder="Command to dispatch to selected agents…"
            data-testid="bulk-widget-command-input"
            className="min-w-0 flex-1 rounded-lg border border-white/12 bg-white/[0.05] px-2 py-1 text-[10.5px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/50"
          />
          <button
            type="submit"
            disabled={busy || !command.trim() || !onDispatchTask || targets.length === 0}
            data-testid="bulk-widget-dispatch-btn"
            className="shrink-0 rounded-lg border border-sky-400/45 bg-sky-500/22 px-2.5 py-1 text-[10.5px] font-semibold text-white hover:bg-sky-500/32 disabled:opacity-40"
          >
            Run
          </button>
        </div>
      </form>

      {/* Footer Utilities & Last Summary */}
      <div className="mt-auto flex flex-wrap items-center justify-between gap-1 border-t border-white/10 pt-1.5 text-[10px]">
        <div className="flex items-center gap-1">
          {onSpawnActiveBotGrid && (
            <button
              type="button"
              onClick={() => onSpawnActiveBotGrid(targets.map((b) => b.id))}
              className="rounded border border-white/12 bg-white/[0.05] px-1.5 py-0.5 text-slate-200 hover:bg-white/12"
            >
              Grid
            </button>
          )}
          {onStartQuickFocus && (
            <button
              type="button"
              onClick={onStartQuickFocus}
              className="rounded border border-white/12 bg-white/[0.05] px-1.5 py-0.5 text-slate-200 hover:bg-white/12"
            >
              Focus
            </button>
          )}
          {onOpenFullLauncher && (
            <button
              type="button"
              onClick={onOpenFullLauncher}
              className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-sky-100 hover:bg-sky-500/25"
            >
              Full (Alt+B)
            </button>
          )}
        </div>
        {lastSummary && (
          <span
            className="truncate font-mono text-[9.5px] tabular-nums text-emerald-300"
            data-testid="bulk-widget-last-summary"
          >
            {`${lastSummary.succeeded}/${lastSummary.total} OK · ${lastSummary.timestamp}`}
          </span>
        )}
      </div>
    </div>
  );
}
