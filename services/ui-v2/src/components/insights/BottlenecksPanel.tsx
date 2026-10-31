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
import { bottleneckReasonLabel } from "@/lib/insightsCodes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loadingEvidence: { id: "misc.insights.bottlenecks.evidence.loading", defaultMessage: "Đang tải bằng chứng…", description: "Spinner khi tải bằng chứng điểm nghẽn" },
  noEvidence: { id: "misc.insights.bottlenecks.evidence.empty", defaultMessage: "Không còn bằng chứng nào trong khoảng này.", description: "Không có bằng chứng trong khoảng thời gian" },
  shift: { id: "misc.insights.bottlenecks.evidence.shift", defaultMessage: "Ca làm {id}", description: "Liên kết tới một ca làm; {id} = 8 ký tự đầu mã ca" },
  evidenceN: { id: "misc.insights.bottlenecks.evidence.item", defaultMessage: "Bằng chứng {n}", description: "Bằng chứng không gắn ca làm; {n} = số thứ tự" },
  step: { id: "misc.insights.bottlenecks.evidence.step", defaultMessage: " · bước {id}", description: "Hậu tố: bước của bằng chứng; {id} = mã bước (giữ dấu cách đầu)" },
  approval: { id: "misc.insights.bottlenecks.evidence.approval", defaultMessage: " · phiếu duyệt {id}", description: "Hậu tố: phiếu duyệt; {id} = 8 ký tự đầu mã phiếu (giữ dấu cách đầu)" },
  lowConfidence: { id: "misc.insights.bottlenecks.row.low-confidence", defaultMessage: "Ít mẫu — chỉ là dấu hiệu", description: "Nhãn cảnh báo điểm nghẽn ít mẫu" },
  topReasons: { id: "misc.insights.bottlenecks.row.top-reasons", defaultMessage: "Lý do nổi bật: {reasons}", description: "Các lý do chính; {reasons} = danh sách nối bằng ·" },
  errorCode: { id: "misc.insights.bottlenecks.row.error-code", defaultMessage: "Mã lỗi hay gặp: {code}", description: "Mã lỗi gặp nhiều nhất; {code} = mã lỗi" },
  samples: { id: "misc.insights.bottlenecks.row.samples", defaultMessage: "{n} mẫu", description: "Số mẫu; {n} = số đã định dạng" },
  setGoal: { id: "misc.insights.bottlenecks.row.set-goal", defaultMessage: "Đặt mục tiêu", description: "Nút tạo mục tiêu từ điểm nghẽn" },
  hideEvidence: { id: "misc.insights.bottlenecks.row.hide-evidence", defaultMessage: "Ẩn bằng chứng", description: "Nút ẩn bằng chứng" },
  showEvidence: { id: "misc.insights.bottlenecks.row.show-evidence", defaultMessage: "Xem bằng chứng", description: "Nút xem bằng chứng" },
  waitP95: { id: "misc.insights.bottlenecks.signal.wait-p95", defaultMessage: "Chờ p95", description: "Tín hiệu: thời gian chờ p95" },
  waitP50: { id: "misc.insights.bottlenecks.signal.wait-p50", defaultMessage: "Chờ p50", description: "Tín hiệu: thời gian chờ p50" },
  pending: { id: "misc.insights.bottlenecks.signal.pending", defaultMessage: "Đang chờ", description: "Tín hiệu: số việc đang chờ" },
  oldest: { id: "misc.insights.bottlenecks.signal.oldest", defaultMessage: "Chờ lâu nhất", description: "Tín hiệu: việc chờ lâu nhất" },
  escalation: { id: "misc.insights.bottlenecks.signal.escalation", defaultMessage: "Mật độ xin duyệt", description: "Tín hiệu: mật độ phải xin duyệt" },
  retry: { id: "misc.insights.bottlenecks.signal.retry", defaultMessage: "Tỷ lệ làm lại", description: "Tín hiệu: tỷ lệ làm lại" },
  blast: { id: "misc.insights.bottlenecks.signal.blast", defaultMessage: "Lan ra khi tắc", description: "Tín hiệu: số việc bị ảnh hưởng khi tắc" },
  handoff: { id: "misc.insights.bottlenecks.signal.handoff", defaultMessage: "Bàn giao lỗi", description: "Tín hiệu: tỷ lệ bàn giao lỗi" },
  heading: { id: "misc.insights.bottlenecks.panel.heading", defaultMessage: "Điểm nghẽn đang kéo chậm công việc", description: "Tiêu đề tab điểm nghẽn" },
  basis: { id: "misc.insights.bottlenecks.panel.basis", defaultMessage: "Dựa trên {shifts} ca làm trong {days} ngày · mốc chờ quá hạn {hours} giờ", description: "Cơ sở tính; {shifts} = số ca làm, {days} = số ngày, {hours} = số giờ SLA chờ" },
  recomputing: { id: "misc.insights.bottlenecks.panel.recomputing", defaultMessage: "Đang tính lại…", description: "Nút tính lại khi đang chạy" },
  recompute: { id: "misc.insights.bottlenecks.panel.recompute", defaultMessage: "Tính lại", description: "Nút tính lại điểm nghẽn" },
  loading: { id: "misc.insights.bottlenecks.panel.loading", defaultMessage: "Đang tải điểm nghẽn…", description: "Spinner khi tải điểm nghẽn" },
  emptyTitle: { id: "misc.insights.bottlenecks.panel.empty-title", defaultMessage: "Chưa phát hiện điểm nghẽn nào", description: "Tiêu đề trạng thái rỗng" },
  emptyHint: { id: "misc.insights.bottlenecks.panel.empty-hint", defaultMessage: "Trong khoảng này không có bước nào chờ lâu, xin duyệt nhiều hay làm lại bất thường.", description: "Gợi ý trạng thái rỗng" },
});

function EvidencePanel({ refId, windowDays }: { refId: string; windowDays: number }) {
  const evidence = useQuery({
    queryKey: ["insights", "bottleneck-evidence", refId, windowDays],
    queryFn: () => insightsApi.bottleneckEvidence(refId, { window_days: windowDays }),
  });

  if (evidence.isLoading) return <Spinner label={t(MSG.loadingEvidence)} />;
  if (evidence.isError) {
    return <ErrorNote message={insightsErrorMessage(evidence.error, "diagnosis.read")} />;
  }
  const items = evidence.data?.evidence ?? [];
  if (items.length === 0) return <p className="text-sm text-muted">{t(MSG.noEvidence)}</p>;

  return (
    <ul role="list" className="flex flex-col gap-1.5">
      {items.map((e, i) => (
        <li key={`${e.run_id ?? e.approval_id ?? e.invocation_id ?? i}-${i}`} className="text-sm">
          {e.run_id ? (
            <Link to={`/runs/${encodeURIComponent(e.run_id)}`} className="font-semibold text-accent hover:underline">
              {t(MSG.shift, { id: e.run_id.slice(0, 8) })}
            </Link>
          ) : (
            <span className="text-ink">{t(MSG.evidenceN, { n: i + 1 })}</span>
          )}
          {e.step_id && <span className="text-muted">{t(MSG.step, { id: e.step_id })}</span>}
          {e.approval_id && <span className="text-muted">{t(MSG.approval, { id: e.approval_id.slice(0, 8) })}</span>}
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
            <h3 className="min-w-0 break-words text-base font-semibold text-ink" data-i18n="user-content">{item.label}</h3>
            {item.low_confidence && (
              <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.lowConfidence)}</Badge>
            )}
          </div>
          <p className="mt-1 break-all font-mono text-xs text-muted">{item.ref}</p>
          {item.top_reasons.length > 0 && (
            <p className="mt-2 text-sm leading-6 text-muted">{t(MSG.topReasons, { reasons: item.top_reasons.map(bottleneckReasonLabel).join(" · ") })}</p>
          )}
          {item.dominant_error_code && (
            <p className="mt-1 break-words text-sm text-status-err">{t(MSG.errorCode, { code: item.dominant_error_code })}</p>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          <span className="text-xs text-muted">{t(MSG.samples, { n: num(item.sample_n) })}</span>
          <div className="flex gap-2">
            {canCreateGoal && (
              <Button variant="ghost" onClick={() => onCreateGoal(item)}>{t(MSG.setGoal)}</Button>
            )}
            <Button variant="ghost" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
              {open ? t(MSG.hideEvidence) : t(MSG.showEvidence)}
            </Button>
          </div>
        </div>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line-soft pt-3 text-sm sm:grid-cols-4">
        <div><dt className="text-xs text-muted">{t(MSG.waitP95)}</dt><dd className="text-ink">{ms(item.signals.p95_wait_ms)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.waitP50)}</dt><dd className="text-ink">{ms(item.signals.p50_wait_ms)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.pending)}</dt><dd className="text-ink">{num(item.signals.pending_n)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.oldest)}</dt><dd className="text-ink">{ms(item.signals.oldest_pending_ms)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.escalation)}</dt><dd className="text-ink">{pct(item.signals.escalation_density)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.retry)}</dt><dd className="text-ink">{pct(item.signals.retry_rate)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.blast)}</dt><dd className="text-ink">{num(item.signals.blocked_blast_radius)}</dd></div>
        <div><dt className="text-xs text-muted">{t(MSG.handoff)}</dt><dd className="text-ink">{pct(item.signals.handoff_failure_rate)}</dd></div>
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
          <h2 id="bottlenecks-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
          {diagnosis.data && (
            <p className="mt-1 text-sm text-muted">
              {t(MSG.basis, { shifts: num(diagnosis.data.run_count), days: windowDays, hours: diagnosis.data.pending_sla_hours })}
            </p>
          )}
        </div>
        {canRefresh.allowed && (
          <Button variant="ghost" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {refresh.isPending ? t(MSG.recomputing) : t(MSG.recompute)}
          </Button>
        )}
      </div>

      {refresh.isError && <ErrorNote message={insightsErrorMessage(refresh.error, "diagnosis.write")} />}
      {diagnosis.isLoading && <Spinner label={t(MSG.loading)} />}
      {diagnosis.isError && <ErrorNote message={insightsErrorMessage(diagnosis.error, "diagnosis.read")} />}

      {!diagnosis.isLoading && !diagnosis.isError && items.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)}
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
