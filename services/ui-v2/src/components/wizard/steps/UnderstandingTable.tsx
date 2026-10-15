import { Card, Badge } from "@/components/ui";
import type { DeriveColumn, DeriveVerify } from "@/lib/types";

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
        <h3 className="font-semibold text-ink">🧩 Cách tính từng cột kết quả</h3>
        <VerifySummary verify={verify} mismatches={mismatches} unknowns={unknowns} />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-muted">
              <th className="border-b border-line py-2 pr-3">Cột kết quả</th>
              <th className="border-b border-line py-2 pr-3">Nguồn dữ liệu</th>
              <th className="border-b border-line py-2 pr-3">Cách tính</th>
              <th className="border-b border-line py-2 pr-3">Kết quả đối chiếu với data mẫu</th>
              <th className="border-b border-line py-2">ƒx</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c) => (
              <tr key={c.output_col}>
                <td className="border-b border-line-soft py-2 pr-3">
                  <code className="rounded bg-card-2 px-1.5 py-0.5 text-xs text-ink">{c.output_col}</code>
                </td>
                <td className="border-b border-line-soft py-2 pr-3 text-muted">
                  {c.sources.length > 0 ? (
                    <span className="flex flex-wrap gap-1">
                      {c.sources.map((s, i) => (
                        <span key={`${s.file}-${s.col}-${i}`} className="rounded bg-card-2 px-1.5 py-0.5 text-xs">
                          {s.file} › {s.col}
                        </span>
                      ))}
                    </span>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </td>
                <td className="border-b border-line-soft py-2 pr-3 text-ink">{c.description || "—"}</td>
                <td className="border-b border-line-soft py-2 pr-3"><VerifiedBadge column={c} /></td>
                <td className="border-b border-line-soft py-2">
                  {c.formula ? (
                    <details className="text-xs">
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
  if (mismatches > 0) return <Badge className="bg-status-warn-bg text-status-warn">⚠ {mismatches} cột chưa khớp</Badge>;
  if (unknowns > 0) return <Badge className="bg-status-info-bg text-status-info">{unknowns} cột chưa rõ nguồn</Badge>;
  const pct = typeof verify?.match_pct === "number" ? ` (${Math.round(verify.match_pct * 100)}%)` : "";
  // §k: đây là verify trên DỮ LIỆU MẪU — nhãn phải nói rõ, "khớp toàn bộ" là bước Kiểm chứng toàn bộ.
  return (
    <span title="Kiểm chứng trên dữ liệu mẫu. Chạy 'Kiểm chứng toàn bộ' bên dưới để xác nhận toàn bộ dữ liệu.">
      <Badge className="bg-status-ok-bg text-status-ok">✓ Khớp trên dữ liệu mẫu{pct}</Badge>
    </span>
  );
}

function VerifiedBadge({ column }: { column: DeriveColumn }) {
  if (column.verified === "match") return <span className="text-status-ok" title="Khớp giá trị mẫu mong muốn">✓ Khớp</span>;
  if (column.verified === "mismatch") {
    return (
      <span className="text-status-warn" title={`Mong muốn: ${fmt(column.sample_expected)} · Nhân viên số tính ra: ${fmt(column.sample_actual)}`}>✗ Lệch</span>
    );
  }
  return <span className="text-muted" title="Chưa suy được nguồn/cách tính cho cột này">Chưa rõ</span>;
}

function fmt(v: unknown): string {
  return v === null || v === undefined ? "—" : String(v);
}
