/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { fetchAnalyticsSummary, type AnalyticsSummary, type WatchFinding } from "@/lib/session";
import type { BotBubble } from "@/lib/companyTypes";

const msgs = defineMessages({
  title: { id: "shell.analytics.title", defaultMessage: "Bảng thống kê vận hành & Hiệu suất Fleet", description: "Title" },
  subtitle: { id: "shell.analytics.subtitle", defaultMessage: "Số liệu tổng hợp trực tiếp từ phiên làm việc Orca, hàng đợi DAG, Ticket và Gate chờ duyệt.", description: "Subtitle" },
  totalBots: { id: "shell.analytics.total-bots", defaultMessage: "Tổng số Bot", description: "Label" },
  totalBotsDesc: { id: "shell.analytics.total-desc", defaultMessage: "Fleet đang kết nối", description: "Label" },
  workingBots: { id: "shell.analytics.working-bots", defaultMessage: "Đang chạy", description: "Label" },
  workingBotsDesc: { id: "shell.analytics.working-desc", defaultMessage: "Tác vụ đang xử lý", description: "Label" },
  waitingBots: { id: "shell.analytics.waiting-bots", defaultMessage: "Chờ duyệt Gate", description: "Label" },
  waitingBotsDesc: { id: "shell.analytics.waiting-desc", defaultMessage: "Cần bạn xác nhận trong chat", description: "Label" },
  completionRate: { id: "shell.analytics.success-rate", defaultMessage: "Tỷ lệ hoàn thành Task", description: "Label" },
  statusTitle: { id: "shell.analytics.status-title", defaultMessage: "Tình trạng Fleet & Hàng đợi", description: "Section title" },
  pipelineTitle: { id: "shell.analytics.pipeline-title", defaultMessage: "Tổng hợp Ticket, Gate & Tích hợp", description: "Section title" },
  refresh: { id: "shell.analytics.refresh", defaultMessage: "Làm mới", description: "Button" },
  syncing: { id: "shell.analytics.syncing", defaultMessage: "Đang đồng bộ…", description: "Syncing button label" },
  loadError: { id: "shell.analytics.load-error", defaultMessage: "Không tải được dữ liệu thống kê", description: "Error loading analytics" },
  loadingServer: { id: "shell.analytics.loading-server", defaultMessage: "Đang tải từ máy chủ…", description: "Loading server text" },
  tasksActiveQueue: { id: "shell.analytics.tasks-active-queue", defaultMessage: "{active} đang chạy · {queued} chờ hàng", description: "Active and queued task count" },
  gatesResolvedSummary: { id: "shell.analytics.gates-summary", defaultMessage: "{resolved} gate đã duyệt · {unassigned} chưa gán", description: "Gates resolved and unassigned summary" },
  tasksSummary: { id: "shell.analytics.tasks-summary", defaultMessage: "{completed} xong / {failed} lỗi (tổng {total} task)", description: "Task completion summary" },
  blockedLabel: { id: "shell.analytics.blocked-label", defaultMessage: "Bị chặn (Blocked)", description: "Blocked bot count label" },
  idleDoneLabel: { id: "shell.analytics.idle-done-label", defaultMessage: "Hoàn thành / Nhàn rỗi", description: "Idle or done bot count label" },
  findingsLabel: { id: "shell.analytics.findings-label", defaultMessage: "Cảnh báo Watchdog hiện có", description: "Watchdog findings count label" },
  findingsCount: { id: "shell.analytics.findings-count", defaultMessage: "{n} cảnh báo", description: "Findings count unit" },
  ticketsRunning: { id: "shell.analytics.tickets-running", defaultMessage: "Ticket đang chạy", description: "Running tickets label" },
  ticketsEscalated: { id: "shell.analytics.tickets-escalated", defaultMessage: "Ticket leo thang / lỗi", description: "Escalated tickets label" },
  ticketsDone: { id: "shell.analytics.tickets-done", defaultMessage: "Ticket đã đóng / hoàn tất", description: "Completed tickets label" },
  webhooksActive: { id: "shell.analytics.webhooks-active", defaultMessage: "Webhook đang kích hoạt", description: "Active webhooks label" },
  botBreakdownTitle: { id: "shell.analytics.bot-breakdown", defaultMessage: "Chi tiết theo Bot", description: "Per-bot breakdown table title" },
  botBreakdownEmpty: { id: "shell.analytics.bot-empty", defaultMessage: "Chưa có bot nào được ghi nhận.", description: "Empty bot breakdown message" },
  colStatus: { id: "shell.analytics.col-status", defaultMessage: "Trạng thái", description: "Bot status column" },
  colActive: { id: "shell.analytics.col-active", defaultMessage: "Đang chạy", description: "Bot active tasks column" },
  colQueue: { id: "shell.analytics.col-queue", defaultMessage: "Hàng đợi", description: "Bot queued tasks column" },
  colDone: { id: "shell.analytics.col-done", defaultMessage: "Hoàn thành", description: "Bot completed tasks column" },
  colFailed: { id: "shell.analytics.col-failed", defaultMessage: "Lỗi", description: "Bot failed tasks column" },
  colGate: { id: "shell.analytics.col-gate", defaultMessage: "Cần bạn (Gate)", description: "Bot pending gates column" },
  colActions: { id: "shell.analytics.col-actions", defaultMessage: "Thao tác", description: "Bot actions column" },
  openChat: { id: "shell.analytics.open-chat", defaultMessage: "Mở chat →", description: "Open bot chat button" },
});

export function AnalyticsDashboard({
  bots = [],
  findings = [],
  onOpenBotChat,
}: {
  bots?: BotBubble[];
  findings?: WatchFinding[];
  onOpenBotChat?: (botId: string) => void;
}) {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAnalyticsSummary(signal);
      setSummary(data);
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") return;
      setError(err instanceof Error ? err.message : t(msgs.loadError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    void load(ac.signal);
    const iv = window.setInterval(() => void load(), 10_000);
    return () => {
      ac.abort();
      window.clearInterval(iv);
    };
  }, [load]);

  const totalBots = summary?.fleet.totalBots ?? bots.length;
  const workingBots = summary?.fleet.working ?? bots.filter((b) => b.status === "working").length;
  const waitingBots = summary?.fleet.waiting ?? bots.filter((b) => b.status === "waiting").length;
  const blockedBots = summary?.fleet.blocked ?? bots.filter((b) => b.status === "blocked").length;
  const idleBots = summary?.fleet.idle ?? bots.filter((b) => b.status === "idle").length;
  const doneBots = summary?.fleet.done ?? bots.filter((b) => b.status === "done").length;

  const successRateLabel =
    summary?.tasks.successRate !== null && summary?.tasks.successRate !== undefined
      ? `${summary.tasks.successRate}%`
      : "—";

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-6" data-testid="analytics-dashboard">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold bbgo-text">{t(msgs.title)}</h1>
            {summary && (
              <span className={`bbgo-chip text-[10px] ${summary.source === "orca" ? "bbgo-chip-orca" : ""}`}>
                {summary.source === "orca" ? "ORCA LIVE" : "LOCAL DB"}
              </span>
            )}
          </div>
          <p className="mt-0.5 text-xs bbgo-muted">{t(msgs.subtitle)}</p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="bbgo-chip cursor-pointer disabled:opacity-50"
          data-testid="analytics-refresh-btn"
        >
          {loading ? t(msgs.syncing) : t(msgs.refresh)}
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.totalBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-white tabular-nums">{totalBots}</p>
          <span className="mt-1 block text-[11px] text-cyan-400">
            {t(msgs.totalBotsDesc)} · {summary?.reposCount ?? 0} repos
          </span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.workingBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-emerald-400 tabular-nums">{workingBots}</p>
          <span className="mt-1 block text-[11px] text-emerald-300">
            {summary ? t(msgs.tasksActiveQueue, { active: summary.tasks.active, queued: summary.tasks.queued }) : t(msgs.workingBotsDesc)}
          </span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.waitingBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-amber-400 tabular-nums">
            {summary?.gates.pending ?? waitingBots}
          </p>
          <span className="mt-1 block text-[11px] text-amber-300">
            {summary
              ? t(msgs.gatesResolvedSummary, { resolved: summary.gates.resolvedTotal, unassigned: summary.gates.unassigned })
              : t(msgs.waitingBotsDesc)}
          </span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.completionRate)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-cyan-300 tabular-nums">{successRateLabel}</p>
          <span className="mt-1 block text-[11px] bbgo-muted tabular-nums">
            {summary
              ? t(msgs.tasksSummary, {
                  completed: summary.tasks.completed,
                  failed: summary.tasks.failed,
                  total: summary.tasks.total,
                })
              : t(msgs.loadingServer)}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.statusTitle)}</h2>
          </div>
          <div className="mt-4 flex flex-col gap-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.workingBots)}</span>
              <span className="font-mono font-semibold text-emerald-400 tabular-nums">{workingBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.waitingBots)}</span>
              <span className="font-mono font-semibold text-amber-400 tabular-nums">{waitingBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.blockedLabel)}</span>
              <span className="font-mono font-semibold text-rose-400 tabular-nums">{blockedBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.idleDoneLabel)}</span>
              <span className="font-mono font-semibold text-slate-300 tabular-nums">{doneBots + idleBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.findingsLabel)}</span>
              <span className="font-mono font-semibold text-cyan-400 tabular-nums">
                {t(msgs.findingsCount, { n: summary?.findingsCount ?? findings.length })}
              </span>
            </div>
          </div>
        </section>

        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.pipelineTitle)}</h2>
          </div>
          <div className="mt-4 flex flex-col gap-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.ticketsRunning)}</span>
              <span className="font-mono font-semibold text-emerald-300 tabular-nums">
                {summary?.tickets.running ?? 0} / {summary?.tickets.total ?? 0}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.ticketsEscalated)}</span>
              <span className="font-mono font-semibold text-rose-400 tabular-nums">
                {summary?.tickets.escalated ?? 0}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.ticketsDone)}</span>
              <span className="font-mono font-semibold text-cyan-300 tabular-nums">
                {summary?.tickets.done ?? 0}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.webhooksActive)}</span>
              <span className="font-mono font-semibold text-white tabular-nums">
                {summary?.webhooksActive ?? 0} endpoint
              </span>
            </div>
          </div>
        </section>
      </div>

      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h2 className="bbgo-text font-semibold">{t(msgs.botBreakdownTitle)}</h2>
          <span className="bbgo-count-chip">{summary?.botBreakdown.length ?? bots.length}</span>
        </div>
        {(summary?.botBreakdown ?? []).length === 0 ? (
          <p className="mt-4 text-xs bbgo-muted">{t(msgs.botBreakdownEmpty)}</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-white/10 text-[11px] uppercase tracking-wider bbgo-muted">
                <tr>
                  <th className="py-2 pr-3">Bot</th>
                  <th className="py-2 px-3">{t(msgs.colStatus)}</th>
                  <th className="py-2 px-3">{t(msgs.colActive)}</th>
                  <th className="py-2 px-3">{t(msgs.colQueue)}</th>
                  <th className="py-2 px-3">{t(msgs.colDone)}</th>
                  <th className="py-2 px-3">{t(msgs.colFailed)}</th>
                  <th className="py-2 px-3">{t(msgs.colGate)}</th>
                  <th className="py-2 pl-3 text-right">{t(msgs.colActions)}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/8">
                {summary!.botBreakdown.map((row) => (
                  <tr key={row.id} className="hover:bg-white/4">
                    <td className="py-2.5 pr-3">
                      <p className="font-semibold text-white">{row.name}</p>
                      <p className="text-[11px] bbgo-muted">{row.repo || row.kind}</p>
                    </td>
                    <td className="py-2.5 px-3 font-mono text-[11px] text-slate-300">{row.status}</td>
                    <td className="py-2.5 px-3 font-mono tabular-nums text-emerald-300">{row.activeTasks}</td>
                    <td className="py-2.5 px-3 font-mono tabular-nums text-slate-300">{row.queuedTasks}</td>
                    <td className="py-2.5 px-3 font-mono tabular-nums text-cyan-300">{row.completedTasks}</td>
                    <td className="py-2.5 px-3 font-mono tabular-nums text-rose-300">{row.failedTasks}</td>
                    <td className="py-2.5 px-3">
                      {row.pendingGates > 0 ? (
                        <span className="inline-flex items-center gap-1 rounded border border-rose-400/50 bg-rose-500/20 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-rose-200">
                          <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                          {row.pendingGates}
                        </span>
                      ) : (
                        <span className="bbgo-muted">0</span>
                      )}
                    </td>
                    <td className="py-2.5 pl-3 text-right">
                      {onOpenBotChat && (
                        <button
                          type="button"
                          onClick={() => onOpenBotChat(row.id)}
                          className="bbgo-task-mini-btn cursor-pointer"
                        >
                          {t(msgs.openChat)}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
