import { useCallback, useEffect, useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  fetchAnalyticsSummary,
  fetchGateAudit,
  fetchTicketBoard,
  type AnalyticsSummary,
  type GateAuditRecord,
  type TicketBoardRow,
  type WatchFinding,
} from "@/lib/session";
import { subscribeLiveEvents } from "@/lib/liveEvents";
import type { BotBubble } from "@/lib/companyTypes";
import { exportAnalyticsCsv, exportAnalyticsPdf, type AnalyticsExportPayload } from "@/lib/analyticsExport";

const msgs = defineMessages({
  title: { id: "shell.analytics.title", defaultMessage: "Bảng thống kê vận hành & Hiệu suất Fleet", description: "Title" },
  subtitle: { id: "shell.analytics.subtitle", defaultMessage: "Số liệu tổng hợp trực tiếp từ phiên làm việc Orca, hàng đợi DAG, Ticket và Gate chờ duyệt.", description: "Subtitle" },
  sourceOrca: { id: "shell.analytics.source-orca", defaultMessage: "ORCA LIVE", description: "Live source badge" },
  sourceLocal: { id: "shell.analytics.source-local", defaultMessage: "LOCAL DB", description: "Local DB source badge" },
  totalBots: { id: "shell.analytics.total-bots", defaultMessage: "Tổng số Bot", description: "Label" },
  totalBotsMeta: { id: "shell.analytics.total-meta", defaultMessage: "Fleet đang kết nối · {n} repos", description: "Total bots meta with repo count" },
  workingBots: { id: "shell.analytics.working-bots", defaultMessage: "Đang chạy", description: "Label" },
  workingBotsDesc: { id: "shell.analytics.working-desc", defaultMessage: "Tác vụ đang xử lý", description: "Label" },
  waitingBots: { id: "shell.analytics.waiting-bots", defaultMessage: "Chờ duyệt Gate", description: "Label" },
  waitingBotsDesc: { id: "shell.analytics.waiting-desc", defaultMessage: "Cần bạn xác nhận trong chat", description: "Label" },
  completionRate: { id: "shell.analytics.success-rate", defaultMessage: "Tỷ lệ hoàn thành Task", description: "Label" },
  statusTitle: { id: "shell.analytics.status-title", defaultMessage: "Tình trạng Fleet & Hàng đợi", description: "Section title" },
  pipelineTitle: { id: "shell.analytics.pipeline-title", defaultMessage: "Tổng hợp Ticket, Gate & Tích hợp", description: "Section title" },
  phaseChartTitle: { id: "shell.analytics.phase-chart-title", defaultMessage: "Phân bổ Phase DAG thực tế", description: "Phase breakdown chart title" },
  phaseChartEmpty: { id: "shell.analytics.phase-chart-empty", defaultMessage: "Chưa có ticket DAG nào trong dự án hiện tại.", description: "Phase breakdown empty state" },
  phaseStat: { id: "shell.analytics.phase-stat", defaultMessage: "{done} xong · {running} chạy · {failed} lỗi / {total}", description: "Phase stacked bar summary" },
  taskDistTitle: { id: "shell.analytics.task-dist-title", defaultMessage: "Biểu đồ hoạt động Task", description: "Task activity chart title" },
  taskActiveLabel: { id: "shell.analytics.task-active-label", defaultMessage: "Đang chạy", description: "Active task legend" },
  taskQueuedLabel: { id: "shell.analytics.task-queued-label", defaultMessage: "Hàng đợi", description: "Queued task legend" },
  taskDoneLabel: { id: "shell.analytics.task-done-label", defaultMessage: "Hoàn thành", description: "Completed task legend" },
  taskFailedLabel: { id: "shell.analytics.task-failed-label", defaultMessage: "Lỗi", description: "Failed task legend" },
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
  botCountUnit: { id: "shell.analytics.bot-unit", defaultMessage: "{n} bot", description: "Bot count with unit" },
  endpointCountUnit: { id: "shell.analytics.endpoint-unit", defaultMessage: "{n} endpoint", description: "Webhook endpoint count with unit" },
  ticketsRunning: { id: "shell.analytics.tickets-running", defaultMessage: "Ticket đang chạy", description: "Running tickets label" },
  ticketsEscalated: { id: "shell.analytics.tickets-escalated", defaultMessage: "Ticket leo thang / lỗi", description: "Escalated tickets label" },
  ticketsDone: { id: "shell.analytics.tickets-done", defaultMessage: "Ticket đã đóng / hoàn tất", description: "Completed tickets label" },
  webhooksActive: { id: "shell.analytics.webhooks-active", defaultMessage: "Webhook đang kích hoạt", description: "Active webhooks label" },
  botBreakdownTitle: { id: "shell.analytics.bot-breakdown", defaultMessage: "Chi tiết theo Bot", description: "Per-bot breakdown table title" },
  botBreakdownEmpty: { id: "shell.analytics.bot-empty", defaultMessage: "Chưa có bot nào được ghi nhận.", description: "Empty bot breakdown message" },
  colBot: { id: "shell.analytics.col-bot", defaultMessage: "Bot", description: "Bot name column" },
  colStatus: { id: "shell.analytics.col-status", defaultMessage: "Trạng thái", description: "Bot status column" },
  colActive: { id: "shell.analytics.col-active", defaultMessage: "Đang chạy", description: "Bot active tasks column" },
  colQueue: { id: "shell.analytics.col-queue", defaultMessage: "Hàng đợi", description: "Bot queued tasks column" },
  colDone: { id: "shell.analytics.col-done", defaultMessage: "Hoàn thành", description: "Bot completed tasks column" },
  colFailed: { id: "shell.analytics.col-failed", defaultMessage: "Lỗi", description: "Bot failed tasks column" },
  colGate: { id: "shell.analytics.col-gate", defaultMessage: "Cần bạn (Gate)", description: "Bot pending gates column" },
  colActions: { id: "shell.analytics.col-actions", defaultMessage: "Thao tác", description: "Bot actions column" },
  openChat: { id: "shell.analytics.open-chat", defaultMessage: "Mở chat →", description: "Open bot chat button" },
  exportCsv: { id: "shell.analytics.export-csv", defaultMessage: "Xuất CSV", description: "Export analytics metrics as CSV button" },
  exportPdf: { id: "shell.analytics.export-pdf", defaultMessage: "Xuất PDF", description: "Export analytics report as PDF button" },
  exportingPdf: { id: "shell.analytics.exporting-pdf", defaultMessage: "Đang xuất PDF…", description: "Busy state while generating PDF report" },
  exportedNotice: { id: "shell.analytics.exported", defaultMessage: "Đã tải báo cáo {file}", description: "Confirmation notice after downloading report" },
  generatedAtLabel: { id: "shell.analytics.generated-at", defaultMessage: "Thời điểm xuất", description: "Report export timestamp label" },
  sourceFieldLabel: { id: "shell.analytics.source-label", defaultMessage: "Nguồn dữ liệu", description: "Report data source label" },
  colRepoLabel: { id: "shell.analytics.col-repo", defaultMessage: "Repo / Loại", description: "Bot repo or kind column in report" },
  phaseDoneWord: { id: "shell.analytics.phase-done-word", defaultMessage: "xong", description: "Phase done word in report" },
  phaseRunWord: { id: "shell.analytics.phase-run-word", defaultMessage: "chạy", description: "Phase running word in report" },
  phaseFailWord: { id: "shell.analytics.phase-fail-word", defaultMessage: "lỗi", description: "Phase failed word in report" },
  auditTitle: { id: "shell.analytics.audit-title", defaultMessage: "Lịch sử quyết định duyệt Gate (Audit Trail)", description: "Tiêu đề bảng lịch sử quyết định duyệt Gate" },
  auditEmpty: { id: "shell.analytics.audit-empty", defaultMessage: "Chưa có quyết định duyệt Gate nào được ghi nhận.", description: "Thông báo khi chưa có bản ghi Gate Audit" },
  auditColTicket: { id: "shell.analytics.audit-col-ticket", defaultMessage: "Ticket / Gate", description: "Cột Ticket và Gate trong bảng Audit" },
  auditColPhase: { id: "shell.analytics.audit-col-phase", defaultMessage: "Phase", description: "Cột Phase trong bảng Audit" },
  auditColAction: { id: "shell.analytics.audit-col-action", defaultMessage: "Quyết định", description: "Cột hành động duyệt Gate trong bảng Audit" },
  auditColActor: { id: "shell.analytics.audit-col-actor", defaultMessage: "Người duyệt", description: "Cột người thực hiện duyệt Gate" },
  auditColNote: { id: "shell.analytics.audit-col-note", defaultMessage: "Ghi chú", description: "Cột ghi chú quyết định Gate" },
  auditColTime: { id: "shell.analytics.audit-col-time", defaultMessage: "Thời gian", description: "Cột thời gian duyệt Gate" },
});

export function AnalyticsDashboard({
  bots = [],
  findings = [],
  orgId,
  onOpenBotChat,
}: {
  bots?: BotBubble[];
  findings?: WatchFinding[];
  orgId?: string;
  onOpenBotChat?: (botId: string) => void;
}) {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [tickets, setTickets] = useState<TicketBoardRow[]>([]);
  const [gateAudit, setGateAudit] = useState<GateAuditRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [exportNotice, setExportNotice] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [sumData, boardData] = await Promise.all([
        fetchAnalyticsSummary(signal),
        orgId ? fetchTicketBoard(orgId).catch(() => []) : Promise.resolve([]),
      ]);
      setSummary(sumData);
      setTickets(boardData);
      if (Array.isArray(sumData.gateAudit)) {
        setGateAudit(sumData.gateAudit);
      } else if (typeof fetchGateAudit === "function") {
        const auditRes = await fetchGateAudit(signal).catch(() => null);
        if (auditRes?.decisions) setGateAudit(auditRes.decisions);
      }
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") return;
      setError(err instanceof Error ? err.message : t(msgs.loadError));
    } finally {
      setLoading(false);
    }
  }, [orgId]);

  useEffect(() => {
    const ac = new AbortController();
    void load(ac.signal);
    const unsub = subscribeLiveEvents(
      ["tickets:updated", "gates:updated", "watchdog:updated"],
      () => {
        void load();
      },
    );
    const iv = window.setInterval(() => void load(), 60_000);
    return () => {
      ac.abort();
      unsub();
      window.clearInterval(iv);
    };
  }, [load]);

  const phaseBreakdown = useMemo(() => {
    const map = new Map<
      string,
      { key: string; total: number; done: number; running: number; failed: number }
    >();
    for (const tk of tickets) {
      const phaseKey = tk.currentPhase || tk.route || "unassigned";
      const entry = map.get(phaseKey) ?? {
        key: phaseKey,
        total: 0,
        done: 0,
        running: 0,
        failed: 0,
      };
      entry.total += 1;
      if (tk.boardStatus === "done" || tk.status === "done" || tk.status === "closed") {
        entry.done += 1;
      } else if (tk.boardStatus === "escalated" || tk.status === "failed" || tk.escalated) {
        entry.failed += 1;
      } else {
        entry.running += 1;
      }
      map.set(phaseKey, entry);
    }
    return Array.from(map.values());
  }, [tickets]);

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

  const activeTasks = summary?.tasks.active ?? 0;
  const queuedTasks = summary?.tasks.queued ?? 0;
  const completedTasks = summary?.tasks.completed ?? 0;
  const failedTasks = summary?.tasks.failed ?? 0;
  const taskChartTotal = Math.max(1, activeTasks + queuedTasks + completedTasks + failedTasks);

  const buildExportPayload = useCallback((): AnalyticsExportPayload => ({
    summary,
    bots,
    findings,
    phaseBreakdown,
    gateAudit,
    labels: {
      reportTitle: t(msgs.title),
      generatedAt: t(msgs.generatedAtLabel),
      sourceLabel: t(msgs.sourceFieldLabel),
      totalBots: t(msgs.totalBots),
      workingBots: t(msgs.workingBots),
      waitingBots: t(msgs.waitingBots),
      completionRate: t(msgs.completionRate),
      taskDistTitle: t(msgs.taskDistTitle),
      phaseChartTitle: t(msgs.phaseChartTitle),
      statusTitle: t(msgs.statusTitle),
      pipelineTitle: t(msgs.pipelineTitle),
      botBreakdownTitle: t(msgs.botBreakdownTitle),
      taskActive: t(msgs.taskActiveLabel),
      taskQueued: t(msgs.taskQueuedLabel),
      taskDone: t(msgs.taskDoneLabel),
      taskFailed: t(msgs.taskFailedLabel),
      blocked: t(msgs.blockedLabel),
      idleDone: t(msgs.idleDoneLabel),
      findings: t(msgs.findingsLabel),
      ticketsRunning: t(msgs.ticketsRunning),
      ticketsEscalated: t(msgs.ticketsEscalated),
      ticketsDone: t(msgs.ticketsDone),
      webhooksActive: t(msgs.webhooksActive),
      colBot: t(msgs.colBot),
      colRepo: t(msgs.colRepoLabel),
      colStatus: t(msgs.colStatus),
      colActive: t(msgs.colActive),
      colQueue: t(msgs.colQueue),
      colDone: t(msgs.colDone),
      colFailed: t(msgs.colFailed),
      colGate: t(msgs.colGate),
      phaseDone: t(msgs.phaseDoneWord),
      phaseRunning: t(msgs.phaseRunWord),
      phaseFailed: t(msgs.phaseFailWord),
      noPhases: t(msgs.phaseChartEmpty),
      noBots: t(msgs.botBreakdownEmpty),
      auditTitle: t(msgs.auditTitle),
      colTicket: t(msgs.auditColTicket),
      colPhase: t(msgs.auditColPhase),
      colAction: t(msgs.auditColAction),
      colActor: t(msgs.auditColActor),
      colNote: t(msgs.auditColNote),
      colTime: t(msgs.auditColTime),
      noAudit: t(msgs.auditEmpty),
    },
  }), [bots, findings, gateAudit, phaseBreakdown, summary]);

  const handleExportCsv = () => {
    setExportNotice(null);
    setError(null);
    try {
      const filename = exportAnalyticsCsv(buildExportPayload());
      setExportNotice(t(msgs.exportedNotice, { file: filename }));
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.loadError));
    }
  };

  const handleExportPdf = () => {
    setExportNotice(null);
    setError(null);
    setExportingPdf(true);
    try {
      const filename = exportAnalyticsPdf(buildExportPayload());
      setExportNotice(t(msgs.exportedNotice, { file: filename }));
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.loadError));
    } finally {
      setExportingPdf(false);
    }
  };

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-6" data-testid="analytics-dashboard">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold bbgo-text">{t(msgs.title)}</h1>
            {summary && (
              <span className={`bbgo-chip text-[10px] ${summary.source === "orca" ? "bbgo-chip-orca" : ""}`}>
                {t(summary.source === "orca" ? msgs.sourceOrca : msgs.sourceLocal)}
              </span>
            )}
          </div>
          <p className="mt-0.5 text-xs bbgo-muted">{t(msgs.subtitle)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={loading && !summary && bots.length === 0}
            className="bbgo-chip cursor-pointer disabled:opacity-50"
            data-testid="analytics-export-csv-btn"
          >
            {t(msgs.exportCsv)}
          </button>
          <button
            type="button"
            onClick={handleExportPdf}
            disabled={exportingPdf || (loading && !summary && bots.length === 0)}
            className="bbgo-chip is-active cursor-pointer disabled:opacity-50"
            data-testid="analytics-export-pdf-btn"
          >
            {exportingPdf ? t(msgs.exportingPdf) : t(msgs.exportPdf)}
          </button>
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
      </div>

      {exportNotice && (
        <div
          className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 px-4 py-2.5 text-xs text-cyan-200"
          data-testid="analytics-export-notice"
        >
          {exportNotice}
        </div>
      )}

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
            {t(msgs.totalBotsMeta, { n: summary?.reposCount ?? 0 })}
          </span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.workingBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-emerald-400 tabular-nums">{workingBots}</p>
          <span className="mt-1 block text-[11px] text-emerald-300">
            {summary ? t(msgs.tasksActiveQueue, { active: activeTasks, queued: queuedTasks }) : t(msgs.workingBotsDesc)}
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
                  completed: completedTasks,
                  failed: failedTasks,
                  total: summary.tasks.total,
                })
              : t(msgs.loadingServer)}
          </span>
        </div>
      </div>

      {/* Activity Charts Row: Task Distribution Bar + Real DAG Phase Breakdown */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="bbgo-card p-5" data-testid="analytics-task-chart">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.taskDistTitle)}</h2>
            <span className="bbgo-count-chip">{summary?.tasks.total ?? 0}</span>
          </div>
          <div className="mt-4 flex flex-col gap-3">
            <div className="flex h-4 w-full overflow-hidden rounded-full bg-white/8">
              {completedTasks > 0 && (
                <div
                  className="bg-cyan-400 transition-all"
                  style={{ width: `${(completedTasks / taskChartTotal) * 100}%` }}
                />
              )}
              {activeTasks > 0 && (
                <div
                  className="bg-emerald-400 transition-all"
                  style={{ width: `${(activeTasks / taskChartTotal) * 100}%` }}
                />
              )}
              {queuedTasks > 0 && (
                <div
                  className="bg-amber-400 transition-all"
                  style={{ width: `${(queuedTasks / taskChartTotal) * 100}%` }}
                />
              )}
              {failedTasks > 0 && (
                <div
                  className="bg-rose-400 transition-all"
                  style={{ width: `${(failedTasks / taskChartTotal) * 100}%` }}
                />
              )}
            </div>
            <div className="grid grid-cols-2 gap-2.5 pt-1 text-xs sm:grid-cols-4">
              <div className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" aria-hidden />
                <span className="bbgo-muted">{t(msgs.taskActiveLabel)}</span>
                <strong className="ml-auto font-mono text-white tabular-nums">{activeTasks}</strong>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-amber-400" aria-hidden />
                <span className="bbgo-muted">{t(msgs.taskQueuedLabel)}</span>
                <strong className="ml-auto font-mono text-white tabular-nums">{queuedTasks}</strong>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-cyan-400" aria-hidden />
                <span className="bbgo-muted">{t(msgs.taskDoneLabel)}</span>
                <strong className="ml-auto font-mono text-white tabular-nums">{completedTasks}</strong>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-400" aria-hidden />
                <span className="bbgo-muted">{t(msgs.taskFailedLabel)}</span>
                <strong className="ml-auto font-mono text-white tabular-nums">{failedTasks}</strong>
              </div>
            </div>
          </div>
        </section>

        <section className="bbgo-card p-5" data-testid="analytics-phase-chart">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.phaseChartTitle)}</h2>
            <span className="bbgo-count-chip">{phaseBreakdown.length}</span>
          </div>
          {phaseBreakdown.length === 0 ? (
            <p className="mt-4 text-xs bbgo-muted">{t(msgs.phaseChartEmpty)}</p>
          ) : (
            <div className="mt-4 flex flex-col gap-3">
              {phaseBreakdown.map((ph) => {
                const denom = Math.max(1, ph.total);
                return (
                  <div key={ph.key} className="flex flex-col gap-1 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-white">{ph.key}</span>
                      <span className="bbgo-muted text-[11px] tabular-nums">
                        {t(msgs.phaseStat, {
                          done: ph.done,
                          running: ph.running,
                          failed: ph.failed,
                          total: ph.total,
                        })}
                      </span>
                    </div>
                    <div className="flex h-2 w-full overflow-hidden rounded-full bg-white/8">
                      {ph.done > 0 && (
                        <div className="bg-cyan-400" style={{ width: `${(ph.done / denom) * 100}%` }} />
                      )}
                      {ph.running > 0 && (
                        <div className="bg-emerald-400" style={{ width: `${(ph.running / denom) * 100}%` }} />
                      )}
                      {ph.failed > 0 && (
                        <div className="bg-rose-400" style={{ width: `${(ph.failed / denom) * 100}%` }} />
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.statusTitle)}</h2>
          </div>
          <div className="mt-4 flex flex-col gap-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.workingBots)}</span>
              <span className="font-mono font-semibold text-emerald-400 tabular-nums">
                {t(msgs.botCountUnit, { n: workingBots })}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.waitingBots)}</span>
              <span className="font-mono font-semibold text-amber-400 tabular-nums">
                {t(msgs.botCountUnit, { n: waitingBots })}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.blockedLabel)}</span>
              <span className="font-mono font-semibold text-rose-400 tabular-nums">
                {t(msgs.botCountUnit, { n: blockedBots })}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.idleDoneLabel)}</span>
              <span className="font-mono font-semibold text-slate-300 tabular-nums">
                {t(msgs.botCountUnit, { n: doneBots + idleBots })}
              </span>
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
                {summary?.tickets.running ?? 0} {"/"} {summary?.tickets.total ?? 0}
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
                {t(msgs.endpointCountUnit, { n: summary?.webhooksActive ?? 0 })}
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
                  <th className="py-2 pr-3">{t(msgs.colBot)}</th>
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
                        <span className="bbgo-muted">{row.pendingGates}</span>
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

      <section className="bbgo-card p-5" data-testid="analytics-gate-audit-section">
        <div className="bbgo-card-head">
          <h2 className="bbgo-text font-semibold">{t(msgs.auditTitle)}</h2>
          <span className="bbgo-count-chip">{gateAudit.length}</span>
        </div>
        {gateAudit.length === 0 ? (
          <p className="mt-4 text-xs bbgo-muted">{t(msgs.auditEmpty)}</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-white/10 text-[11px] uppercase tracking-wider bbgo-muted">
                <tr>
                  <th className="py-2 pr-3">{t(msgs.auditColTicket)}</th>
                  <th className="py-2 px-3">{t(msgs.auditColPhase)}</th>
                  <th className="py-2 px-3">{t(msgs.auditColAction)}</th>
                  <th className="py-2 px-3">{t(msgs.auditColActor)}</th>
                  <th className="py-2 px-3">{t(msgs.auditColNote)}</th>
                  <th className="py-2 pl-3 text-right">{t(msgs.auditColTime)}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/8">
                {gateAudit.slice(0, 50).map((dec, idx) => (
                  <tr key={dec.id || `${dec.gateId}-${dec.tsMs}-${idx}`} className="hover:bg-white/4">
                    <td className="py-2.5 pr-3">
                      <p className="font-semibold text-white">{dec.ticketTitle || dec.ticketId}</p>
                      <p className="font-mono text-[10.5px] bbgo-muted">{dec.gateId}</p>
                    </td>
                    <td className="py-2.5 px-3 font-mono text-[11px] text-slate-300">{dec.phase || "—"}</td>
                    <td className="py-2.5 px-3">
                      <span
                        className={`inline-block rounded px-1.5 py-0.5 font-mono text-[10.5px] font-semibold ${
                          dec.action.includes("approv")
                            ? "bg-emerald-500/15 text-emerald-300"
                            : dec.action.includes("escalat")
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-amber-500/15 text-amber-300"
                        }`}
                      >
                        {dec.action}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-slate-300">{dec.decidedBy}</td>
                    <td className="py-2.5 px-3 text-slate-300">{dec.note || "—"}</td>
                    <td className="py-2.5 pl-3 text-right font-mono text-[11px] bbgo-muted tabular-nums">
                      {dec.tsMs ? new Date(dec.tsMs).toLocaleString() : "—"}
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
