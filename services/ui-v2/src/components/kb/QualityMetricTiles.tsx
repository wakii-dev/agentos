/**
 * Ô chỉ số M1–M6, M9 + M3a tách đôi (R-19). Mỗi ô: tỷ lệ, tử/mẫu, ý nghĩa bằng lời.
 * Mẫu số 0 ⇒ "—" và câu "Chưa có FAQ đủ điều kiện", KHÔNG BAO GIỜ "0 %".
 * Vượt cổng (R-10b) và KHAC cần xem thủ công hiện RIÊNG, không trộn vào tỷ lệ.
 */
import type { KbQualityMetrics, KbRatio } from "@/lib/kbLifecycleTypes";
import { formatRatio, METRIC_INFO, type KbMetricCode } from "@/lib/kbQualityLabels";
import { Card } from "@/components/ui";

const TILE_CODES: Exclude<KbMetricCode, "M3a" | "M7" | "M8">[] = ["M1", "M2", "M3", "M4", "M5", "M6", "M9"];

function RatioLine({ ratio }: { ratio: KbRatio }) {
  if (ratio.denominator === 0) {
    return <p className="text-xs text-muted">Chưa có FAQ đủ điều kiện trong khoảng lọc.</p>;
  }
  return (
    <p className="text-xs text-muted">
      {ratio.numerator.toLocaleString("vi-VN")} / {ratio.denominator.toLocaleString("vi-VN")} FAQ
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
        {breached && <p className="text-xs font-semibold text-status-err">Vượt ngưỡng tuần gần nhất</p>}
        <p className="mt-1 text-xs leading-5 text-muted">{info.meaning}</p>
        <p className="text-xs leading-5 text-muted">Cách tính: {info.formula}.</p>
      </article>
    </Card>
  );
}

/** Ô "Vượt cổng" (R-10b, v2 R-52): đếm riêng, không phải một tỷ lệ M1–M9. */
function GateOverrideTile({ counts }: { counts: KbQualityMetrics["gate_overridden"] }) {
  return (
    <Card>
      <article aria-label="Vượt cổng" className="flex flex-col gap-1">
        <p className="text-xs font-semibold uppercase text-muted">Đếm riêng</p>
        <h4 className="text-sm font-semibold text-ink">Vượt cổng</h4>
        <p className="text-2xl font-semibold text-ink">{counts.ai.toLocaleString("vi-VN")}</p>
        <p className="text-xs text-muted">FAQ do AI sinh · mọi nguồn: {counts.all.toLocaleString("vi-VN")}</p>
        <p className="mt-1 text-xs leading-5 text-muted">
          FAQ Trưởng bộ phận duyệt bằng cách vượt cổng bám văn bản (có lý do). Số này theo dõi riêng;
          FAQ đó vẫn có trong các tỷ lệ phía trên.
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
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Tổng quan">
        {[
          ["FAQ đã có quyết định", metrics.decided],
          ["Đã duyệt", metrics.published],
          ["Huỷ", metrics.cancelled],
        ].map(([label, n]) => (
          <div key={label as string} className="rounded-xl bg-card-2 px-3 py-2">
            <dt className="text-xs text-muted">{label}</dt>
            <dd className="text-lg font-semibold text-ink">{(n as number).toLocaleString("vi-VN")}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs leading-5 text-muted">
        Chỉ tính FAQ do AI sinh, lần quyết định đầu tiên (M9 tính trên FAQ thêm lẻ).
      </p>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {TILE_CODES.map((code) => (
          <QualityTile key={code} code={code} ratio={metrics[code]} breached={breachedMetrics.has(code)} />
        ))}
        <GateOverrideTile counts={metrics.gate_overridden} />
      </div>

      <Card>
        <section aria-labelledby="kb-quality-m3a" className="flex flex-col gap-2">
          <h4 id="kb-quality-m3a" className="text-sm font-semibold text-ink">M3a — {m3a.name}</h4>
          <p className="text-xs text-muted">{m3a.meaning}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {([["Nguyên bản AI", metrics.M3a.original], ["Đã bị người sửa", metrics.M3a.edited]] as const).map(
              ([label, r]) => (
                <div key={label} className="rounded-xl bg-card-2 px-3 py-2">
                  <p className="text-xs text-muted">{label}</p>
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
          {metrics.flagged_manual_review.count} FAQ huỷ với mã “{metrics.flagged_manual_review.code}”
          được tính tạm và cần người xem lại thủ công.
        </p>
      )}
      {(metrics.excluded.removed_before_decision > 0 || Object.keys(metrics.excluded.cancel_codes).length > 0) && (
        <p className="text-xs leading-5 text-muted">
          Loại khỏi M1–M6, M8: {metrics.excluded.removed_before_decision} FAQ bị gỡ trước khi có quyết định
          {Object.entries(metrics.excluded.cancel_codes).map(([code, n]) => `; ${n} FAQ huỷ mã ${code}`).join("")}.
        </p>
      )}
    </div>
  );
}
