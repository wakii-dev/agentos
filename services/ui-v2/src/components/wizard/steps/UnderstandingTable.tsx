import { Card, Badge } from "@/components/ui";
import type { DeriveColumn, DeriveVerify } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.understanding-table.title", defaultMessage: "🧩 Cách tính từng cột kết quả", description: "Tiêu đề bảng cách tính từng cột (chỉ đọc, sau khi dựng)" },
  colOutput: { id: "teach.understanding-table.col-output", defaultMessage: "Cột kết quả", description: "Tiêu đề cột bảng: tên cột kết quả" },
  colSources: { id: "teach.understanding-table.col-sources", defaultMessage: "Nguồn dữ liệu", description: "Tiêu đề cột bảng: các cột nguồn" },
  colFormula: { id: "teach.understanding-table.col-formula", defaultMessage: "Cách tính", description: "Tiêu đề cột bảng: mô tả cách tính" },
  colVerify: { id: "teach.understanding-table.col-verify", defaultMessage: "Kết quả đối chiếu với data mẫu", description: "Tiêu đề cột bảng: kết quả đối chiếu trên dữ liệu mẫu" },
  mismatches: { id: "teach.understanding-table.mismatches", defaultMessage: "⚠ {n} cột chưa khớp", description: "Huy hiệu: số cột chưa khớp" },
  unknowns: { id: "teach.understanding-table.unknowns", defaultMessage: "{n} cột chưa rõ nguồn", description: "Huy hiệu: số cột chưa suy được nguồn" },
  sampleTitle: { id: "teach.understanding-table.sample-title", defaultMessage: "Kiểm chứng trên dữ liệu mẫu. Chạy “Kiểm chứng trên dữ liệu thật” bên dưới để xác nhận toàn bộ dữ liệu.", description: "Tooltip huy hiệu khớp trên dữ liệu mẫu; tên nút khớp teach.full-validate-panel.start" },
  sampleMatch: { id: "teach.understanding-table.sample-match", defaultMessage: "✓ Khớp trên dữ liệu mẫu{pct}", description: "Huy hiệu khớp trên dữ liệu mẫu; {pct} = ' (95%)' hoặc rỗng, dính liền" },
  match: { id: "teach.understanding-table.match", defaultMessage: "✓ Khớp", description: "Trạng thái cột: khớp" },
  matchTitle: { id: "teach.understanding-table.match-title", defaultMessage: "Khớp giá trị mẫu mong muốn", description: "Tooltip trạng thái khớp" },
  mismatch: { id: "teach.understanding-table.mismatch", defaultMessage: "✗ Lệch", description: "Trạng thái cột: lệch" },
  mismatchTitle: { id: "teach.understanding-table.mismatch-title", defaultMessage: "Mong muốn: {expected} · Nhân viên số tính ra: {actual}", description: "Tooltip trạng thái lệch: giá trị mong muốn và giá trị tính ra" },
  unknown: { id: "teach.understanding-table.unknown", defaultMessage: "Chưa rõ", description: "Trạng thái cột: chưa rõ" },
  unknownTitle: { id: "teach.understanding-table.unknown-title", defaultMessage: "Chưa suy được nguồn/cách tính cho cột này", description: "Tooltip trạng thái chưa rõ" },
});

/**
 * View SAU BUILD (3.3) — bảng "cách tính từng cột" READ-ONLY kèm badge verified (verify-trên-
 * expected chạy ở 3.3, spec §g). Chỉnh sửa nằm ở DescribeColumnsTable (3.1/3.2), không ở đây.
 */
export function UnderstandingTable({
  columns,
  verify,
}: {
  columns: DeriveColumn[];
  verify?: DeriveVerify;
}) {
  const mismatches = columns.filter((c) => c.verified === "mismatch").length;
  const unknowns = columns.filter((c) => c.verified === "unknown").length;

  return (
    <Card className="mb-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-ink">{t(MSG.title)}</h3>
        <VerifySummary verify={verify} mismatches={mismatches} unknowns={unknowns} />
      </div>
      <div className="scrollbar-ui overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-muted">
              <th className="border-b border-line py-2 pr-3">{t(MSG.colOutput)}</th>
              <th className="border-b border-line py-2 pr-3">{t(MSG.colSources)}</th>
              <th className="border-b border-line py-2 pr-3">{t(MSG.colFormula)}</th>
              <th className="border-b border-line py-2 pr-3">{t(MSG.colVerify)}</th>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- formula symbol, not copy */}
              <th className="border-b border-line py-2">ƒx</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c) => (
              <tr key={c.output_col}>
                <td className="border-b border-line-soft py-2 pr-3">
                  <code className="rounded bg-card-2 px-1.5 py-0.5 text-xs text-ink" data-i18n="user-content">{c.output_col}</code>
                </td>
                <td className="border-b border-line-soft py-2 pr-3 text-muted">
                  {c.sources.length > 0 ? (
                    <span className="flex flex-wrap gap-1">
                      {c.sources.map((s, i) => (
                        <span key={`${s.file}-${s.col}-${i}`} className="rounded bg-card-2 px-1.5 py-0.5 text-xs" data-i18n="user-content">
                          {s.file} › {s.col}
                        </span>
                      ))}
                    </span>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </td>
                <td className="border-b border-line-soft py-2 pr-3 text-ink" data-i18n="user-content">{c.description || "—"}</td>
                <td className="border-b border-line-soft py-2 pr-3"><VerifiedBadge column={c} /></td>
                <td className="border-b border-line-soft py-2">
                  {c.formula ? (
                    <details className="text-xs">
                      {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx -- formula symbol, not copy */}
                      <summary className="cursor-pointer text-accent">ƒx</summary>
                      <code className="mt-1 block rounded bg-card-2 px-1.5 py-0.5 text-xs text-accent">{c.formula}</code>
                    </details>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function VerifySummary({ verify, mismatches, unknowns }: { verify?: DeriveVerify; mismatches: number; unknowns: number }) {
  if (mismatches > 0) return <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.mismatches, { n: mismatches })}</Badge>;
  if (unknowns > 0) return <Badge className="bg-status-info-bg text-status-info">{t(MSG.unknowns, { n: unknowns })}</Badge>;
  const pct = typeof verify?.match_pct === "number" ? ` (${Math.round(verify.match_pct * 100)}%)` : "";
  // §k: đây là verify trên DỮ LIỆU MẪU — nhãn phải nói rõ, "khớp toàn bộ" là bước Kiểm chứng toàn bộ.
  return (
    <span title={t(MSG.sampleTitle)}>
      <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.sampleMatch, { pct })}</Badge>
    </span>
  );
}

function VerifiedBadge({ column }: { column: DeriveColumn }) {
  if (column.verified === "match") return <span className="text-status-ok" title={t(MSG.matchTitle)}>{t(MSG.match)}</span>;
  if (column.verified === "mismatch") {
    return (
      <span className="text-status-warn" title={t(MSG.mismatchTitle, { expected: fmt(column.sample_expected), actual: fmt(column.sample_actual) })}>{t(MSG.mismatch)}</span>
    );
  }
  return <span className="text-muted" title={t(MSG.unknownTitle)}>{t(MSG.unknown)}</span>;
}

function fmt(v: unknown): string {
  return v === null || v === undefined ? "—" : String(v);
}
