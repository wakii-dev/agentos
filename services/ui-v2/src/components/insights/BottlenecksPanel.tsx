/**
 * Tab "Điểm nghẽn" của màn `/insights` (parity v2 `/insights/bottlenecks`).
 *
 * Danh sách điểm nghẽn đã xếp hạng (`GET /diagnosis/bottlenecks`) + bằng chứng cụ thể
 * cho một điểm nghẽn (`/{ref}/evidence`) + tính lại ảnh chụp (`POST /diagnosis/refresh`,
 * quyền `diagnosis.write`).
 *
 * `low_confidence` (ít mẫu) được nói rõ trên từng dòng — xếp hạng dựa trên vài ca làm
 * thì không được trình bày như kết luận chắc chắn.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { Badge, Button, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { useCapability } from "@/lib/useCapability";
import { ms, num, pct } from "@/components/insights/format";
import {
  bottleneckKindLabel, insightsApi, insightsErrorMessage, type Bottleneck,
} from "@/lib/insightsApi";

function EvidencePanel({ refId, windowDays }: { refId: string; windowDays: number }) {
  const evidence = useQuery({
    queryKey: ["insights", "bottleneck-evidence", refId, windowDays],
    queryFn: () => insightsApi.bottleneckEvidence(refId, { window_days: windowDays }),
  });

  if (evidence.isLoading) return <Spinner label="Đang tải bằng chứng…" />;
  if (evidence.isError) {
    return <ErrorNote message={insightsErrorMessage(evidence.error, "diagnosis.read")} />;
  }
  const items = evidence.data?.evidence ?? [];
  if (items.length === 0) return <p className="text-sm text-muted">Không còn bằng chứng nào trong khoảng này.</p>;

  return (
    <ul role="list" className="flex flex-col gap-1.5">
      {items.map((e, i) => (
        <li key={`${e.run_id ?? e.approval_id ?? e.invocation_id ?? i}-${i}`} className="text-sm">
          {e.run_id ? (
            <Link to={`/runs/${encodeURIComponent(e.run_id)}`} className="font-semibold text-accent hover:underline">
              Ca làm {e.run_id.slice(0, 8)}
            </Link>
          ) : (
            <span className="text-ink">Bằng chứng {i + 1}</span>
          )}
          {e.step_id && <span className="text-muted"> · bước {e.step_id}</span>}
          {e.approval_id && <span className="text-muted"> · phiếu duyệt {e.approval_id.slice(0, 8)}</span>}
        </li>
      ))}
    </ul>
  );
}

function BottleneckRow({
  item, windowDays, onCreateGoal, canCreateGoal,
}: {
  item: Bottleneck;
  windowDays: number;
  onCreateGoal: (b: Bottleneck) => void;
  canCreateGoal: boolean;
}) {
  const [open, setOpen] = useState(false);
  const panelId = `bn-panel-${item.rank}`;

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="bg-line-soft text-muted">#{item.rank}</Badge>
            <Badge className="bg-tab-runs-bg text-tab-runs">{bottleneckKindLabel(item.kind)}</Badge>
            <h3 className="text-base font-semibold text-ink">{item.label}</h3>
            {item.low_confidence && (
              <Badge className="bg-status-warn-bg text-status-warn">Ít mẫu — chỉ là dấu hiệu</Badge>
            )}
          </div>
          <p className="mt-1 font-mono text-xs text-muted">{item.ref}</p>
          {item.top_reasons.length > 0 && (
            <p className="mt-2 text-sm leading-6 text-muted">Lý do nổi bật: {item.top_reasons.join(" · ")}</p>
          )}
          {item.dominant_error_code && (
            <p className="mt-1 text-sm text-status-err">Mã lỗi hay gặp: {item.dominant_error_code}</p>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          <span className="text-xs text-muted">{num(item.sample_n)} mẫu</span>
          <div className="flex gap-2">
            {canCreateGoal && (
              <Button variant="ghost" onClick={() => onCreateGoal(item)}>Đặt mục tiêu</Button>
            )}
            <Button variant="ghost" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
              {open ? "Ẩn bằng chứng" : "Xem bằng chứng"}
            </Button>
          </div>
        </div>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line-soft pt-3 text-sm sm:grid-cols-4">
        <div><dt className="text-xs text-muted">Chờ p95</dt><dd className="text-ink">{ms(item.signals.p95_wait_ms)}</dd></div>
        <div><dt className="text-xs text-muted">Chờ p50</dt><dd className="text-ink">{ms(item.signals.p50_wait_ms)}</dd></div>
        <div><dt className="text-xs text-muted">Đang chờ</dt><dd className="text-ink">{num(item.signals.pending_n)}</dd></div>
        <div><dt className="text-xs text-muted">Chờ lâu nhất</dt><dd className="text-ink">{ms(item.signals.oldest_pending_ms)}</dd></div>
        <div><dt className="text-xs text-muted">Mật độ xin duyệt</dt><dd className="text-ink">{pct(item.signals.escalation_density)}</dd></div>
        <div><dt className="text-xs text-muted">Tỷ lệ làm lại</dt><dd className="text-ink">{pct(item.signals.retry_rate)}</dd></div>
        <div><dt className="text-xs text-muted">Lan ra khi tắc</dt><dd className="text-ink">{num(item.signals.blocked_blast_radius)}</dd></div>
        <div><dt className="text-xs text-muted">Bàn giao lỗi</dt><dd className="text-ink">{pct(item.signals.handoff_failure_rate)}</dd></div>
      </dl>

      {open && (
        <div id={panelId} className="mt-3 border-t border-line-soft pt-3">
          <EvidencePanel refId={item.ref} windowDays={windowDays} />
        </div>
      )}
    </Card>
  );
}

export function BottlenecksPanel({
  windowDays, onCreateGoal,
}: {
  windowDays: number;
  onCreateGoal: (b: Bottleneck) => void;
}) {
  const queryClient = useQueryClient();
  const canRefresh = useCapability("diagnosis.write");
  const canCreateGoal = useCapability("goals.write");

  const diagnosis = useQuery({
    queryKey: ["insights", "bottlenecks", windowDays],
    queryFn: () => insightsApi.bottlenecks({ window_days: windowDays }),
  });

  const refresh = useMutation({
    mutationFn: () => insightsApi.refreshDiagnosis({ window_days: windowDays }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["insights", "bottlenecks"] }),
  });

  const items = diagnosis.data?.bottlenecks ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="bottlenecks-heading">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="bottlenecks-heading" className="text-base font-semibold text-ink">Điểm nghẽn đang kéo chậm công việc</h2>
          {diagnosis.data && (
            <p className="mt-1 text-sm text-muted">
              Dựa trên {num(diagnosis.data.run_count)} ca làm trong {windowDays} ngày · mốc chờ quá hạn{" "}
              {diagnosis.data.pending_sla_hours} giờ
            </p>
          )}
        </div>
        {canRefresh.allowed && (
          <Button variant="ghost" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {refresh.isPending ? "Đang tính lại…" : "Tính lại"}
          </Button>
        )}
      </div>

      {refresh.isError && <ErrorNote message={insightsErrorMessage(refresh.error, "diagnosis.write")} />}
      {diagnosis.isLoading && <Spinner label="Đang tải điểm nghẽn…" />}
      {diagnosis.isError && <ErrorNote message={insightsErrorMessage(diagnosis.error, "diagnosis.read")} />}

      {!diagnosis.isLoading && !diagnosis.isError && items.length === 0 && (
        <EmptyState
          title="Chưa phát hiện điểm nghẽn nào"
          hint="Trong khoảng này không có bước nào chờ lâu, xin duyệt nhiều hay làm lại bất thường."
        />
      )}

      {items.map((b) => (
        <BottleneckRow
          key={b.ref}
          item={b}
          windowDays={windowDays}
          onCreateGoal={onCreateGoal}
          canCreateGoal={canCreateGoal.allowed}
        />
      ))}
    </section>
  );
}
