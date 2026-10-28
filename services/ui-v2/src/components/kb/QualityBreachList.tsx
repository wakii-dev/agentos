/**
 * Ngưỡng cảnh báo §11.3 kiểm tại thời điểm xem (R-19, D-11). Ba loại tách bạch:
 * `breach` (vượt thật), `not_configured` (chưa có ngưỡng — không tự bịa ra),
 * `not_supported` (chỉ số không áp dụng cho kỳ này). Chỉ đọc.
 */
import { Link } from "react-router-dom";
import type { KbQualityBreach, KbQualityBreaches, KbQualityPeriod } from "@/lib/kbLifecycleTypes";
import {
  BREACH_KIND_LABELS, formatShare, metricLabel, PERIOD_LABELS,
} from "@/lib/kbQualityLabels";
import { Card, ErrorNote, Spinner } from "@/components/ui";
import { documentHref } from "@/components/kb/QualityDocumentList";

const KIND_CLS: Record<KbQualityBreach["kind"], string> = {
  breach: "bg-status-err-bg text-status-err",
  not_configured: "bg-status-warn-bg text-status-warn",
  not_supported: "bg-card-2 text-muted",
};
const KIND_ORDER: KbQualityBreach["kind"][] = ["breach", "not_configured", "not_supported"];

function scopeText(b: KbQualityBreach) {
  const s = b.scope ?? {};
  if (typeof s.document_id === "number") {
    const name = `${s.display_code ? `${String(s.display_code)} · ` : ""}${String(s.title ?? `#${s.document_id}`)}`;
    return <Link className="text-accent hover:underline" to={documentHref(s.document_id)}>{name}</Link>;
  }
  if (s.since && s.until) return <span>{String(s.since).slice(0, 10)} → {String(s.until).slice(0, 10)}</span>;
  return null;
}

function BreachRow({ b }: { b: KbQualityBreach }) {
  return (
    <li className="flex flex-col gap-1 rounded-xl border border-line px-3 py-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${KIND_CLS[b.kind]}`}>
          {BREACH_KIND_LABELS[b.kind]}
        </span>
        <span className="font-medium text-ink">{metricLabel(b.metric)}</span>
        {b.reason_code && <span className="text-xs text-muted">mã {b.reason_code}</span>}
        {b.department && <span className="text-xs text-muted">· phòng ban {b.department}</span>}
      </div>
      {b.kind === "breach" && (
        <p className="text-xs text-muted">
          Giá trị {b.value === null || b.value === undefined ? "—" : formatShare(b.value)}
          {b.max_ratio !== undefined && ` > ngưỡng ${formatShare(b.max_ratio)}`}
          {b.numerator !== undefined && ` (${b.numerator}/${b.denominator})`}
          {b.sample !== undefined && `, cỡ mẫu ${b.sample}${b.min_count !== undefined ? ` ≥ ${b.min_count}` : ""}`}
          {" · "}{scopeText(b)}
        </p>
      )}
      {b.kind === "not_configured" && (
        <p className="text-xs text-muted">Chưa có ngưỡng đang dùng — thêm ở Cấu hình → Ngưỡng cảnh báo AI.</p>
      )}
    </li>
  );
}

export function QualityBreachList({
  period, onPeriod, data, isLoading, error,
}: {
  period: KbQualityPeriod;
  onPeriod: (p: KbQualityPeriod) => void;
  data?: KbQualityBreaches;
  isLoading: boolean;
  error: string;
}) {
  const items = [...(data?.items ?? [])].sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind));
  const breaches = items.filter((i) => i.kind === "breach").length;
  return (
    <Card>
      <section aria-labelledby="kb-quality-breaches" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h4 id="kb-quality-breaches" className="text-sm font-semibold text-ink">Ngưỡng cảnh báo</h4>
            <p className="text-xs text-muted">
              Kiểm theo ngưỡng đang cấu hình{data ? `, ngày ${data.today}` : ""}. Chỉ “Vượt ngưỡng” mới gửi thông báo.
            </p>
          </div>
          <div role="group" aria-label="Kỳ kiểm ngưỡng" className="flex gap-1">
            {(["week", "document"] as const).map((p) => (
              <button
                key={p} type="button" aria-pressed={period === p} onClick={() => onPeriod(p)}
                className={`rounded-xl px-3 py-1.5 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                  period === p ? "bg-accent text-accent-ink" : "bg-card-2 text-muted hover:text-ink"}`}
              >
                {PERIOD_LABELS[p]}
              </button>
            ))}
          </div>
        </div>
        {isLoading && <Spinner />}
        {error && <ErrorNote message={error} />}
        {data && (
          <p className="text-sm text-ink" role="status">
            {breaches > 0 ? `${breaches} chỉ số vượt ngưỡng.` : "Không có chỉ số nào vượt ngưỡng."}
          </p>
        )}
        {items.length > 0 && (
          <ul className="flex flex-col gap-2" aria-label="Kết quả kiểm ngưỡng">
            {items.map((b, i) => <BreachRow key={`${b.kind}-${b.metric}-${b.reason_code ?? ""}-${i}`} b={b} />)}
          </ul>
        )}
      </section>
    </Card>
  );
}
