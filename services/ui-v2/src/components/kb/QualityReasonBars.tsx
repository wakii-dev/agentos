/**
 * M7 — phân bổ lý do huỷ (R-19). Thanh ngang CSS bằng semantic token (repo chưa có thư
 * viện biểu đồ; không thêm dependency). Bảng ẩn cho trình đọc màn hình là danh sách
 * có nhãn đầy đủ; mã `counts_for_ai=false` (vd LOI_OCR) được đánh dấu "không tính vào AI".
 */
import type { KbQualityMetrics } from "@/lib/kbLifecycleTypes";
import { formatShare, METRIC_INFO } from "@/lib/kbQualityLabels";
import { Card } from "@/components/ui";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  basis: { id: "kb.quality-reason-bars.basis", defaultMessage: "Tính trên {n} FAQ huỷ do AI sinh, kể cả mã không tính vào đánh giá AI.", description: "Cơ sở tính M7" },
  empty: { id: "kb.quality-reason-bars.empty", defaultMessage: "Chưa có FAQ bị huỷ trong khoảng lọc.", description: "Rỗng" },
  list: { id: "kb.quality-reason-bars.list", defaultMessage: "Phân bổ lý do huỷ", description: "aria-label" },
  notAi: { id: "kb.quality-reason-bars.not-ai", defaultMessage: "không tính vào AI", description: "Badge" },
});

export function QualityReasonBars({
  m7, reasonLabels,
}: { m7: KbQualityMetrics["M7"]; reasonLabels: Record<string, string> }) {
  const info = METRIC_INFO.M7;
  return (
    <Card>
      <section aria-labelledby="kb-quality-m7" className="flex flex-col gap-3">
        <div>
          {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- metric code M7, same in every language */}
          <h4 id="kb-quality-m7" className="text-sm font-semibold text-ink">M7 — {info.name}</h4>
          <p className="text-xs text-muted">
            {info.meaning} {t(MSG.basis, { n: fmtNumber(m7.total) })}
          </p>
        </div>
        {m7.reasons.length === 0 ? (
          <p className="text-sm text-muted">{t(MSG.empty)}</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label={t(MSG.list)}>
            {m7.reasons.map((r) => {
              const pct = r.share === null ? 0 : Math.round(r.share * 1000) / 10;
              const label = reasonLabels[r.code] ?? r.code;
              return (
                <li key={r.code} className="flex flex-col gap-1">
                  <div className="flex items-baseline justify-between gap-2 text-sm">
                    <span className="text-ink">
                      {label} <span className="text-xs text-muted">({r.code})</span>
                      {!r.counts_for_ai && (
                        <span className="ml-2 rounded-full bg-card-2 px-2 py-0.5 text-xs text-muted">
                          {t(MSG.notAi)}
                        </span>
                      )}
                    </span>
                    <span className="shrink-0 text-xs text-muted">
                      {fmtNumber(r.count)} · {r.share === null ? "—" : formatShare(r.share)}
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-card-2" aria-hidden="true">
                    <div
                      className={r.counts_for_ai ? "h-full rounded-full bg-accent" : "h-full rounded-full bg-muted"}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </Card>
  );
}
