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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  code: { id: "kb.quality-breach-list.code", defaultMessage: "mã {code}", description: "Mã lý do" },
  dept: { id: "kb.quality-breach-list.dept", defaultMessage: "· phòng ban {d}", description: "Phòng ban" },
  value: { id: "kb.quality-breach-list.value", defaultMessage: "Giá trị {v}", description: "Giá trị chỉ số" },
  max: { id: "kb.quality-breach-list.max", defaultMessage: " > ngưỡng {v}", description: "Hậu tố ngưỡng (giữ dấu cách đầu)" },
  sample: { id: "kb.quality-breach-list.sample", defaultMessage: ", cỡ mẫu {n}", description: "Hậu tố cỡ mẫu" },
  notConfigured: { id: "kb.quality-breach-list.not-configured", defaultMessage: "Chưa có ngưỡng đang dùng — thêm ở Cấu hình → Ngưỡng cảnh báo AI.", description: "Chưa cấu hình" },
  title: { id: "kb.quality-breach-list.title", defaultMessage: "Ngưỡng cảnh báo", description: "Tiêu đề" },
  checked: { id: "kb.quality-breach-list.checked", defaultMessage: "Kiểm theo ngưỡng đang cấu hình. Chỉ “Vượt ngưỡng” mới gửi thông báo.", description: "Mô tả (không có ngày)" },
  checkedAt: { id: "kb.quality-breach-list.checked-at", defaultMessage: "Kiểm theo ngưỡng đang cấu hình, ngày {d}. Chỉ “Vượt ngưỡng” mới gửi thông báo.", description: "Mô tả kèm ngày" },
  period: { id: "kb.quality-breach-list.period", defaultMessage: "Kỳ kiểm ngưỡng", description: "aria-label" },
  breaches: { id: "kb.quality-breach-list.breaches", defaultMessage: "{n} chỉ số vượt ngưỡng.", description: "Số chỉ số vượt" },
  none: { id: "kb.quality-breach-list.none", defaultMessage: "Không có chỉ số nào vượt ngưỡng.", description: "Không vượt" },
  results: { id: "kb.quality-breach-list.results", defaultMessage: "Kết quả kiểm ngưỡng", description: "aria-label" },
});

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
        {b.reason_code && <span className="text-xs text-muted">{t(MSG.code, { code: b.reason_code })}</span>}
        {b.department && <span className="text-xs text-muted">{t(MSG.dept, { d: b.department })}</span>}
      </div>
      {b.kind === "breach" && (
        <p className="text-xs text-muted">
          {t(MSG.value, { v: b.value === null || b.value === undefined ? "—" : formatShare(b.value) })}
          {b.max_ratio !== undefined && t(MSG.max, { v: formatShare(b.max_ratio) })}
          {b.numerator !== undefined && ` (${b.numerator}/${b.denominator})`}
          {b.sample !== undefined && `${t(MSG.sample, { n: b.sample })}${b.min_count !== undefined ? ` ≥ ${b.min_count}` : ""}`}
          {" · "}{scopeText(b)}
        </p>
      )}
      {b.kind === "not_configured" && (
        <p className="text-xs text-muted">{t(MSG.notConfigured)}</p>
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
            <h4 id="kb-quality-breaches" className="text-sm font-semibold text-ink">{t(MSG.title)}</h4>
            <p className="text-xs text-muted">
              {data ? t(MSG.checkedAt, { d: data.today }) : t(MSG.checked)}
            </p>
          </div>
          <div role="group" aria-label={t(MSG.period)} className="flex gap-1">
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
            {breaches > 0 ? t(MSG.breaches, { n: breaches }) : t(MSG.none)}
          </p>
        )}
        {items.length > 0 && (
          <ul className="flex flex-col gap-2" aria-label={t(MSG.results)}>
            {items.map((b, i) => <BreachRow key={`${b.kind}-${b.metric}-${b.reason_code ?? ""}-${i}`} b={b} />)}
          </ul>
        )}
      </section>
    </Card>
  );
}
