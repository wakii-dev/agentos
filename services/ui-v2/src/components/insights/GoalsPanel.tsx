/**
 * Tab "Mục tiêu" của màn `/insights` (parity v2 `/insights/goals`).
 *
 * `GET /goals` đã enrich `realized_value · expected_value · progress_pct · status`,
 * nên FE không tự tính tiến độ. `trackable === false` nghĩa là số đo đó chưa đo được
 * cho đơn vị — nói rõ, không hiện 0%.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { useCapability } from "@/lib/useCapability";
import { fmtDateTime } from "@/lib/format";
import { Sparkline } from "@/components/insights/Sparkline";
import { num } from "@/components/insights/format";
import { GoalForm } from "@/components/insights/GoalForm";
import {
  goalStatusLabel, insightsApi, insightsErrorMessage, metricLabel, type Bottleneck,
  type Objective,
} from "@/lib/insightsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loadingSeries: { id: "misc.insights.goals.series.loading", defaultMessage: "Đang tải diễn biến…", description: "Spinner khi tải diễn biến mục tiêu" },
  noPoints: { id: "misc.insights.goals.series.empty", defaultMessage: "Chưa có điểm đo nào — diễn biến xuất hiện sau khi có ca làm mới.", description: "Chưa có điểm đo cho mục tiêu" },
  seriesLabel: { id: "misc.insights.goals.series.label", defaultMessage: "Giá trị thực tế theo thời gian", description: "Mô tả biểu đồ diễn biến mục tiêu" },
  notTrackable: { id: "misc.insights.goals.card.not-trackable", defaultMessage: "Chưa đo được số này", description: "Nhãn: số đo chưa đo được cho đơn vị" },
  summary: { id: "misc.insights.goals.card.summary", defaultMessage: "{metric} · {direction, select, decrease {giảm} other {tăng}} từ {from} tới {to} · hạn {date}", description: "Tóm tắt mục tiêu; {metric} = tên số đo, {direction} = decrease|increase, {from}/{to} = mốc/đích, {date} = hạn" },
  linked: { id: "misc.insights.goals.card.linked", defaultMessage: "Gắn với điểm nghẽn: {ref}", description: "Mục tiêu gắn với điểm nghẽn; {ref} = mã điểm nghẽn" },
  percent: { id: "misc.insights.goals.card.percent", defaultMessage: "{n}%", description: "Tiến độ phần trăm; {n} = số nguyên" },
  actual: { id: "misc.insights.goals.card.actual", defaultMessage: "thực tế {realized} · kỳ vọng {expected}", description: "Giá trị thực tế và kỳ vọng; {realized}/{expected} = số đã định dạng" },
  hideSeries: { id: "misc.insights.goals.card.hide-series", defaultMessage: "Ẩn diễn biến", description: "Nút ẩn diễn biến" },
  showSeries: { id: "misc.insights.goals.card.show-series", defaultMessage: "Xem diễn biến", description: "Nút xem diễn biến" },
  meta: { id: "misc.insights.goals.card.meta", defaultMessage: "Lấy mốc {date} · tạo bởi {by}", description: "Thông tin mốc; {date} = thời điểm lấy mốc, {by} = người tạo" },
  heading: { id: "misc.insights.goals.panel.heading", defaultMessage: "Mục tiêu cải thiện", description: "Tiêu đề tab mục tiêu" },
  sub: { id: "misc.insights.goals.panel.subtitle", defaultMessage: "Tiến độ so với kỳ vọng do hệ thống tính từ số đo thật.", description: "Mô tả tab mục tiêu" },
  add: { id: "misc.insights.goals.panel.add", defaultMessage: "Thêm mục tiêu", description: "Nút thêm mục tiêu" },
  loading: { id: "misc.insights.goals.panel.loading", defaultMessage: "Đang tải mục tiêu…", description: "Spinner khi tải mục tiêu" },
  emptyTitle: { id: "misc.insights.goals.panel.empty-title", defaultMessage: "Chưa có mục tiêu nào", description: "Tiêu đề trạng thái rỗng" },
  emptyHint: { id: "misc.insights.goals.panel.empty-hint", defaultMessage: "Đặt mục tiêu để theo dõi một số đo đi đúng hướng — có thể đặt ngay từ một điểm nghẽn ở tab bên cạnh.", description: "Gợi ý trạng thái rỗng" },
});

function GoalSeries({ objectiveId }: { objectiveId: string }) {
  const series = useQuery({
    queryKey: ["insights", "goal-series", objectiveId],
    queryFn: () => insightsApi.goalSeries(objectiveId),
  });

  if (series.isLoading) return <Spinner label={t(MSG.loadingSeries)} />;
  if (series.isError) return <ErrorNote message={insightsErrorMessage(series.error, "goals.read")} />;

  const points = series.data?.series ?? [];
  if (points.length === 0) {
    return <p className="text-sm text-muted">{t(MSG.noPoints)}</p>;
  }
  return (
    <Sparkline
      label={t(MSG.seriesLabel)}
      points={points.map((p) => ({ label: p.observed_at.slice(0, 10), value: p.realized_value }))}
    />
  );
}

function GoalCard({ objective }: { objective: Objective }) {
  const [open, setOpen] = useState(false);
  const status = goalStatusLabel(objective.status);
  const panelId = `goal-series-${objective.objective_id}`;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-ink" data-i18n="user-content">{objective.title}</h3>
            <Badge className={status.cls}>{status.text}</Badge>
            {objective.trackable === false && (
              <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.notTrackable)}</Badge>
            )}
          </div>
          <p className="mt-1 text-sm text-muted">
            {t(MSG.summary, {
              metric: metricLabel(objective.metric_key),
              direction: objective.direction === "decrease" ? "decrease" : "increase",
              from: num(objective.baseline_value),
              to: num(objective.target_value),
              date: objective.horizon_date,
            })}
          </p>
          {objective.bottleneck_ref?.ref && (
            <p className="mt-1 font-mono text-xs text-muted">{t(MSG.linked, { ref: objective.bottleneck_ref.ref })}</p>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <span className="text-2xl font-semibold text-ink">
            {objective.progress_pct == null ? "—" : t(MSG.percent, { n: String(Math.round(objective.progress_pct)) })}
          </span>
          <span className="text-xs text-muted">
            {t(MSG.actual, { realized: num(objective.realized_value), expected: num(objective.expected_value) })}
          </span>
          <Button variant="ghost" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
            {open ? t(MSG.hideSeries) : t(MSG.showSeries)}
          </Button>
        </div>
      </div>

      {open && (
        <div id={panelId} className="mt-3 border-t border-line-soft pt-3">
          <GoalSeries objectiveId={objective.objective_id} />
          <p className="mt-2 text-xs text-muted">
            {t(MSG.meta, { date: fmtDateTime(objective.baseline_at), by: objective.created_by })}
          </p>
        </div>
      )}
    </Card>
  );
}

export function GoalsPanel({
  pendingBottleneck, onConsumeBottleneck,
}: {
  /** Điểm nghẽn vừa bấm "Đặt mục tiêu" ở tab trước — mở sẵn form. */
  pendingBottleneck?: Bottleneck | null;
  onConsumeBottleneck: () => void;
}) {
  const [creating, setCreating] = useState(false);
  const queryClient = useQueryClient();
  const canWrite = useCapability("goals.write");

  const goals = useQuery({
    queryKey: ["insights", "goals"],
    queryFn: () => insightsApi.listGoals(),
  });

  const showForm = creating || Boolean(pendingBottleneck);
  const items = goals.data?.objectives ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="goals-heading">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="goals-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
          <p className="mt-1 text-sm text-muted">{t(MSG.sub)}</p>
        </div>
        {canWrite.allowed && !showForm && <Button onClick={() => setCreating(true)}>{t(MSG.add)}</Button>}
      </div>

      {showForm && (
        <GoalForm
          fromBottleneck={pendingBottleneck ?? null}
          onCancel={() => {
            setCreating(false);
            onConsumeBottleneck();
          }}
          onDone={() => {
            setCreating(false);
            onConsumeBottleneck();
            queryClient.invalidateQueries({ queryKey: ["insights", "goals"] });
          }}
        />
      )}

      {goals.isLoading && <Spinner label={t(MSG.loading)} />}
      {goals.isError && <ErrorNote message={insightsErrorMessage(goals.error, "goals.read")} />}

      {!goals.isLoading && !goals.isError && items.length === 0 && !showForm && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)}
        />
      )}

      {items.map((o) => (
        <GoalCard key={o.objective_id} objective={o} />
      ))}
    </section>
  );
}
