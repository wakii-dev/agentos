/**
 * Ô chỉ số M1–M6, M9 + M3a tách đôi (R-19). Mỗi ô: tỷ lệ, tử/mẫu, ý nghĩa bằng lời.
 * Mẫu số 0 ⇒ "—" và câu "Chưa có FAQ đủ điều kiện", KHÔNG BAO GIỜ "0 %".
 * Vượt cổng (R-10b) và KHAC cần xem thủ công hiện RIÊNG, không trộn vào tỷ lệ.
 */
import type { KbQualityMetrics, KbRatio } from "@/lib/kbLifecycleTypes";
import { formatRatio, METRIC_INFO, type KbMetricCode } from "@/lib/kbQualityLabels";
import { Card } from "@/components/ui";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noData: { id: "kb.quality-metric-tiles.no-data", defaultMessage: "Chưa có FAQ đủ điều kiện trong khoảng lọc.", description: "Không có dữ liệu" },
  ratio: { id: "kb.quality-metric-tiles.ratio", defaultMessage: "{num} / {den} FAQ", description: "Tử số/mẫu số" },
  breached: { id: "kb.quality-metric-tiles.breached", defaultMessage: "Vượt ngưỡng tuần gần nhất", description: "Badge" },
  formula: { id: "kb.quality-metric-tiles.formula", defaultMessage: "Cách tính: {f}.", description: "Công thức" },
  override: { id: "kb.quality-metric-tiles.override", defaultMessage: "Vượt cổng", description: "Tên ô vượt cổng" },
  separate: { id: "kb.quality-metric-tiles.separate", defaultMessage: "Đếm riêng", description: "Nhãn trên ô" },
  allSources: { id: "kb.quality-metric-tiles.all-sources", defaultMessage: "FAQ do AI sinh · mọi nguồn: {n}", description: "Đếm vượt cổng" },
  overrideNote: { id: "kb.quality-metric-tiles.override-note", defaultMessage: "FAQ Trưởng bộ phận duyệt bằng cách vượt cổng bám văn bản (có lý do). Số này theo dõi riêng; FAQ đó vẫn có trong các tỷ lệ phía trên.", description: "Giải thích" },
  overview: { id: "kb.quality-metric-tiles.overview", defaultMessage: "Tổng quan", description: "aria-label" },
  decided: { id: "kb.quality-metric-tiles.decided", defaultMessage: "FAQ đã có quyết định", description: "Ô tổng quan" },
  published: { id: "kb.quality-metric-tiles.published", defaultMessage: "Đã duyệt", description: "Ô tổng quan" },
  cancelled: { id: "kb.quality-metric-tiles.cancelled", defaultMessage: "Huỷ", description: "Ô tổng quan" },
  scopeNote: { id: "kb.quality-metric-tiles.scope-note", defaultMessage: "Chỉ tính FAQ do AI sinh, lần quyết định đầu tiên (M9 tính trên FAQ thêm lẻ).", description: "Ghi chú" },
  original: { id: "kb.quality-metric-tiles.original", defaultMessage: "Nguyên bản AI", description: "Nhóm M3a" },
  edited: { id: "kb.quality-metric-tiles.edited", defaultMessage: "Đã bị người sửa", description: "Nhóm M3a" },
  flagged: { id: "kb.quality-metric-tiles.flagged", defaultMessage: "{n} FAQ huỷ với mã “{code}” được tính tạm và cần người xem lại thủ công.", description: "FAQ huỷ cần xem lại" },
  excluded: { id: "kb.quality-metric-tiles.excluded", defaultMessage: "Loại khỏi M1–M6, M8: {n} FAQ bị gỡ trước khi có quyết định{codes}.", description: "Ghi chú loại trừ; {codes} = danh sách mã" },
  excludedCode: { id: "kb.quality-metric-tiles.excluded-code", defaultMessage: "; {n} FAQ huỷ mã {code}", description: "Một mã loại trừ (giữ dấu ; đầu)" },
});

const TILE_CODES: Exclude<KbMetricCode, "M3a" | "M7" | "M8">[] = ["M1", "M2", "M3", "M4", "M5", "M6", "M9"];

function RatioLine({ ratio }: { ratio: KbRatio }) {
  if (ratio.denominator === 0) {
    return <p className="text-xs text-muted">{t(MSG.noData)}</p>;
  }
  return (
    <p className="text-xs text-muted">
      {t(MSG.ratio, { num: fmtNumber(ratio.numerator), den: fmtNumber(ratio.denominator) })}
    </p>
  );
}

export function QualityTile({ code, ratio, breached }: { code: KbMetricCode; ratio: KbRatio; breached?: boolean }) {
  const info = METRIC_INFO[code];
  return (
    <Card className={breached ? "border-status-err" : undefined}>
      <article aria-label={`${code} ${info.name}`} className="flex flex-col gap-1">
        <p className="text-xs font-semibold uppercase text-muted">{code}</p>
        <h4 className="text-sm font-semibold text-ink">{info.name}</h4>
        <p className="text-2xl font-semibold text-ink">{formatRatio(ratio)}</p>
        <RatioLine ratio={ratio} />
        {breached && <p className="text-xs font-semibold text-status-err">{t(MSG.breached)}</p>}
        <p className="mt-1 text-xs leading-5 text-muted">{info.meaning}</p>
        <p className="text-xs leading-5 text-muted">{t(MSG.formula, { f: info.formula })}</p>
      </article>
    </Card>
  );
}

/** Ô "Vượt cổng" (R-10b, v2 R-52): đếm riêng, không phải một tỷ lệ M1–M9. */
function GateOverrideTile({ counts }: { counts: KbQualityMetrics["gate_overridden"] }) {
  return (
    <Card>
      <article aria-label={t(MSG.override)} className="flex flex-col gap-1">
        <p className="text-xs font-semibold uppercase text-muted">{t(MSG.separate)}</p>
        <h4 className="text-sm font-semibold text-ink">{t(MSG.override)}</h4>
        <p className="text-2xl font-semibold text-ink">{fmtNumber(counts.ai)}</p>
        <p className="text-xs text-muted">{t(MSG.allSources, { n: fmtNumber(counts.all) })}</p>
        <p className="mt-1 text-xs leading-5 text-muted">
          {t(MSG.overrideNote)}
        </p>
      </article>
    </Card>
  );
}

export function QualityMetricTiles({
  metrics, breachedMetrics,
}: { metrics: KbQualityMetrics; breachedMetrics: Set<string> }) {
  const m3a = METRIC_INFO.M3a;
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label={t(MSG.overview)}>
        {([
          [MSG.decided, metrics.decided],
          [MSG.published, metrics.published],
          [MSG.cancelled, metrics.cancelled],
        ] as const).map(([label, n]) => (
          <div key={label.id} className="rounded-xl bg-card-2 px-3 py-2">
            <dt className="text-xs text-muted">{t(label)}</dt>
            <dd className="text-lg font-semibold text-ink">{fmtNumber(n)}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs leading-5 text-muted">
        {t(MSG.scopeNote)}
      </p>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {TILE_CODES.map((code) => (
          <QualityTile key={code} code={code} ratio={metrics[code]} breached={breachedMetrics.has(code)} />
        ))}
        <GateOverrideTile counts={metrics.gate_overridden} />
      </div>

      <Card>
        <section aria-labelledby="kb-quality-m3a" className="flex flex-col gap-2">
          {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- metric code M3a, same in every language */}
          <h4 id="kb-quality-m3a" className="text-sm font-semibold text-ink">M3a — {m3a.name}</h4>
          <p className="text-xs text-muted">{m3a.meaning}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {([[MSG.original, metrics.M3a.original], [MSG.edited, metrics.M3a.edited]] as const).map(
              ([label, r]) => (
                <div key={label.id} className="rounded-xl bg-card-2 px-3 py-2">
                  <p className="text-xs text-muted">{t(label)}</p>
                  <p className="text-lg font-semibold text-ink">{formatRatio(r)}</p>
                  <RatioLine ratio={r} />
                </div>
              ),
            )}
          </div>
        </section>
      </Card>

      {metrics.flagged_manual_review.count > 0 && (
        <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-sm text-status-warn" role="status">
          {t(MSG.flagged, { n: metrics.flagged_manual_review.count, code: metrics.flagged_manual_review.code })}
        </p>
      )}
      {(metrics.excluded.removed_before_decision > 0 || Object.keys(metrics.excluded.cancel_codes).length > 0) && (
        <p className="text-xs leading-5 text-muted">
          {t(MSG.excluded, {
            n: metrics.excluded.removed_before_decision,
            codes: Object.entries(metrics.excluded.cancel_codes).map(([code, n]) => t(MSG.excludedCode, { n, code })).join(""),
          })}
        </p>
      )}
    </div>
  );
}
