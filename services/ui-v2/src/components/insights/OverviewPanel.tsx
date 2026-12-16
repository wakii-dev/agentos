/**
 * Tab "Tổng quan" của màn "Giá trị & điểm nghẽn" (spec portal-topbar-dashboard-overview R-3, R-4, R-6).
 *
 * MỘT lần gọi `GET /insights/overview?days=N`: mọi số đã đi qua đúng luật xem của danh sách mà ô đó mở
 * ra, nên số trên ô = số dòng người đọc thấy khi bấm vào. FE không tính lại số nào — chỉ định dạng và
 * dựng liên kết (`lib/overviewLinks.ts`). `my_tasks === null` = người xem không có quyền mở "Việc chờ
 * tôi" ⇒ ô ẩn (không hiện 0).
 */
import { useQuery } from "@tanstack/react-query";
import { ErrorNote, Spinner } from "@/components/ui";
import { Sparkline } from "@/components/insights/Sparkline";
import { Group, RankList, StatCell } from "@/components/insights/OverviewCells";
import { MSG } from "@/components/insights/OverviewPanel.messages";
import { pct } from "@/components/insights/format";
import { failedReasonLabel } from "@/components/approvals/FailedRunsPanel.messages";
import { insightsApi, insightsErrorMessage, type InsightsOverview } from "@/lib/insightsApi";
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { fmtDecideTime, overviewLinks as link } from "@/lib/overviewLinks";
import { workflowDisplayName } from "@/lib/workflowName";

export const OVERVIEW_KEY = ["insights", "overview"] as const;

const ERR = "text-status-err";
const WARN = "text-status-warn";
const OK = "text-status-ok";

/** Tô màu cảnh báo chỉ khi có việc chờ (0 thì để màu thường — không báo động giả). */
const alertTone = (n: number, tone: string): string | undefined => (n > 0 ? tone : undefined);

function AttentionGroup({ data }: { data: InsightsOverview }) {
  const a = data.attention;
  return (
    <Group title={t(MSG.groupAttention)}>
      <StatCell
        to={link.pending()} label={t(MSG.pending)} value={fmtNumber(a.approvals_pending)}
        tone={alertTone(a.approvals_pending, WARN)}
        extra={{ to: link.pendingOldest(), text: t(MSG.pendingOver24h, { n: fmtNumber(a.approvals_pending_over_24h) }) }}
      />
      <StatCell
        to={link.failed("needs_review")} label={t(MSG.needsReview)} value={fmtNumber(a.needs_review)}
        tone={alertTone(a.needs_review, WARN)}
      />
      <StatCell
        to={link.failed("system")} label={t(MSG.systemErrors)} value={fmtNumber(a.system_errors)}
        tone={alertTone(a.system_errors, ERR)}
      />
      {a.my_tasks !== null && (
        <StatCell to={link.tasks()} label={t(MSG.myTasks)} value={fmtNumber(a.my_tasks)} tone={alertTone(a.my_tasks, WARN)} />
      )}
    </Group>
  );
}

function RunsGroup({ data }: { data: InsightsOverview }) {
  const { runs, window_days: days } = data;
  const trend = runs.daily.map((d) => {
    const finished = d.succeeded + d.failed;
    return { label: d.day, value: finished > 0 ? d.succeeded / finished : null };
  });
  return (
    <Group title={t(MSG.groupRuns, { d: days })}>
      <StatCell to={link.runs("team", days, undefined, "succeeded")} label={t(MSG.succeeded)} value={fmtNumber(runs.succeeded)} tone={OK} />
      <StatCell to={link.runs("errors", days)} label={t(MSG.failed)} value={fmtNumber(runs.failed)} tone={alertTone(runs.failed, ERR)} />
      <StatCell to={link.runs("pending", days)} label={t(MSG.waiting)} value={fmtNumber(runs.waiting)} />
      <StatCell to={link.runs("team", days)} label={t(MSG.successRate)} value={pct(runs.success_rate)}>
        <Sparkline points={trend} label={t(MSG.trend)} format={pct} />
      </StatCell>
    </Group>
  );
}

function ApprovalsGroup({ data }: { data: InsightsOverview }) {
  const a = data.approvals;
  return (
    <Group title={t(MSG.groupApprovals, { d: data.window_days })}>
      <StatCell to={link.approved(data.window_start)} label={t(MSG.approved)} value={fmtNumber(a.approved)} tone={OK} />
      <StatCell to={link.rejected(data.window_start)} label={t(MSG.rejected)} value={fmtNumber(a.rejected)} />
      <StatCell to={link.cancelled(data.window_start)} label={t(MSG.cancelled)} value={fmtNumber(a.cancelled)} />
      <StatCell to={link.decided(data.window_start)} label={t(MSG.avgDecide)} value={fmtDecideTime(a.avg_decide_seconds)} />
    </Group>
  );
}

function HintsGroup({ data }: { data: InsightsOverview }) {
  const { top_failing_workflows: workflows, top_failure_reasons: reasons, window_days: days } = data;
  return (
    <Group title={t(MSG.groupHints)}>
      <RankList
        title={t(MSG.topWorkflows)} rows={workflows} empty={t(MSG.noHints)}
        to={(w) => link.runs("errors", days, w.workflow_id)}
        name={(w) => {
          const n = workflowDisplayName(w.name, w.workflow_id);
          return <span data-i18n={n.isUserContent ? "user-content" : undefined}>{n.text}</span>;
        }}
        ariaOf={(w) => t(MSG.topWorkflowAria, { name: workflowDisplayName(w.name, w.workflow_id).text, n: fmtNumber(w.failed) })}
        tail={(w) => t(MSG.failedCount, { n: fmtNumber(w.failed) })}
      />
      <RankList
        title={t(MSG.topReasons)} rows={reasons} empty={t(MSG.noHints)}
        to={() => link.failed()}
        name={(r) => failedReasonLabel(r.code)}
        ariaOf={(r) => t(MSG.topReasonAria, { reason: failedReasonLabel(r.code), n: fmtNumber(r.count) })}
        tail={(r) => t(MSG.reasonCount, { n: fmtNumber(r.count) })}
      />
    </Group>
  );
}

export function OverviewPanel({ days }: { days: number }) {
  const overview = useQuery({ queryKey: [...OVERVIEW_KEY, days], queryFn: () => insightsApi.overview(days) });
  if (overview.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (overview.isError || !overview.data) {
    return <ErrorNote message={insightsErrorMessage(overview.error, "metrics.read")} onRetry={() => { void overview.refetch(); }} />;
  }
  return (
    <div data-testid="overview-panel">
      <h2 className="sr-only">{t(MSG.heading)}</h2>
      <AttentionGroup data={overview.data} />
      <RunsGroup data={overview.data} />
      <ApprovalsGroup data={overview.data} />
      <HintsGroup data={overview.data} />
    </div>
  );
}
