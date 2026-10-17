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
  GOAL_STATUS_LABELS, insightsApi, insightsErrorMessage, metricLabel, type Bottleneck,
  type Objective,
} from "@/lib/insightsApi";

function GoalSeries({ objectiveId }: { objectiveId: string }) {
  const series = useQuery({
    queryKey: ["insights", "goal-series", objectiveId],
    queryFn: () => insightsApi.goalSeries(objectiveId),
  });

  if (series.isLoading) return <Spinner label="Đang tải diễn biến…" />;
  if (series.isError) return <ErrorNote message={insightsErrorMessage(series.error, "goals.read")} />;

  const points = series.data?.series ?? [];
  if (points.length === 0) {
    return <p className="text-sm text-muted">Chưa có điểm đo nào — diễn biến xuất hiện sau khi có ca làm mới.</p>;
  }
  return (
    <Sparkline
      label="Giá trị thực tế theo thời gian"
      points={points.map((p) => ({ label: p.observed_at.slice(0, 10), value: p.realized_value }))}
    />
  );
}

function GoalCard({ objective }: { objective: Objective }) {
  const [open, setOpen] = useState(false);
  const status = GOAL_STATUS_LABELS[objective.status] ?? { text: objective.status, cls: "bg-line-soft text-muted" };
  const panelId = `goal-series-${objective.objective_id}`;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-ink">{objective.title}</h3>
            <Badge className={status.cls}>{status.text}</Badge>
            {objective.trackable === false && (
              <Badge className="bg-status-warn-bg text-status-warn">Chưa đo được số này</Badge>
            )}
          </div>
          <p className="mt-1 text-sm text-muted">
            {metricLabel(objective.metric_key)} · {objective.direction === "decrease" ? "giảm" : "tăng"} từ{" "}
            {num(objective.baseline_value)} tới {num(objective.target_value)} · hạn {objective.horizon_date}
          </p>
          {objective.bottleneck_ref?.ref && (
            <p className="mt-1 font-mono text-xs text-muted">Gắn với điểm nghẽn: {objective.bottleneck_ref.ref}</p>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <span className="text-2xl font-semibold text-ink">
            {objective.progress_pct == null ? "—" : `${Math.round(objective.progress_pct)}%`}
          </span>
          <span className="text-xs text-muted">
            thực tế {num(objective.realized_value)} · kỳ vọng {num(objective.expected_value)}
          </span>
          <Button variant="ghost" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
            {open ? "Ẩn diễn biến" : "Xem diễn biến"}
          </Button>
        </div>
      </div>

      {open && (
        <div id={panelId} className="mt-3 border-t border-line-soft pt-3">
          <GoalSeries objectiveId={objective.objective_id} />
          <p className="mt-2 text-xs text-muted">
            Lấy mốc {fmtDateTime(objective.baseline_at)} · tạo bởi {objective.created_by}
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
          <h2 id="goals-heading" className="text-base font-semibold text-ink">Mục tiêu cải thiện</h2>
          <p className="mt-1 text-sm text-muted">Tiến độ so với kỳ vọng do hệ thống tính từ số đo thật.</p>
        </div>
        {canWrite.allowed && !showForm && <Button onClick={() => setCreating(true)}>Thêm mục tiêu</Button>}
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

      {goals.isLoading && <Spinner label="Đang tải mục tiêu…" />}
      {goals.isError && <ErrorNote message={insightsErrorMessage(goals.error, "goals.read")} />}

      {!goals.isLoading && !goals.isError && items.length === 0 && !showForm && (
        <EmptyState
          title="Chưa có mục tiêu nào"
          hint="Đặt mục tiêu để theo dõi một số đo đi đúng hướng — có thể đặt ngay từ một điểm nghẽn ở tab bên cạnh."
        />
      )}

      {items.map((o) => (
        <GoalCard key={o.objective_id} objective={o} />
      ))}
    </section>
  );
}
