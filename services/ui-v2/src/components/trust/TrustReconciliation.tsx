import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Card, Spinner, Badge } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noData: { id: "misc.trust.reconciliation.no-data", defaultMessage: "Không có số liệu.", description: "Khối số liệu rỗng" },
  loading: { id: "misc.trust.reconciliation.loading", defaultMessage: "Đang tải đối soát…", description: "Spinner khi tải đối soát" },
  building: { id: "misc.trust.reconciliation.building", defaultMessage: "Đang tính đối soát…", description: "Đối soát đang được tính" },
  failed: { id: "misc.trust.reconciliation.failed", defaultMessage: "Tính đối soát thất bại.", description: "Tính đối soát lỗi" },
  heading: { id: "misc.trust.reconciliation.heading", defaultMessage: "Đối soát", description: "Tiêu đề thẻ đối soát" },
  discrepancy: { id: "misc.trust.reconciliation.discrepancy", defaultMessage: "Có chênh lệch — cần kiểm", description: "Huy hiệu có chênh lệch" },
  match: { id: "misc.trust.reconciliation.match", defaultMessage: "Khớp", description: "Huy hiệu số liệu khớp" },
  alert: { id: "misc.trust.reconciliation.alert", defaultMessage: "Số liệu chưa khớp hoàn toàn. Hãy kiểm tra các mục được tô đỏ trước khi coi là xong.", description: "Cảnh báo chênh lệch" },
  step: { id: "misc.trust.reconciliation.step", defaultMessage: "Bước: {id}", description: "Tiêu đề khối theo bước; {id} = mã bước" },
  summary: { id: "misc.trust.reconciliation.summary", defaultMessage: "Tổng hợp", description: "Tiêu đề phần tổng hợp" },
  coverage: { id: "misc.trust.reconciliation.coverage", defaultMessage: "Độ phủ", description: "Tiêu đề phần độ phủ" },
  provenance: { id: "misc.trust.reconciliation.provenance", defaultMessage: "Nguồn từng dòng (provenance) — {n} dòng", description: "Tiêu đề bảng nguồn từng dòng; {n} = số dòng" },
});

/** Đọc số dạng số từ giá trị unknown (fail-safe). */
function asNumber(v: unknown): number | null {
  if (typeof v === "number" && !Number.isNaN(v)) return v;
  if (typeof v === "string" && v.trim() !== "" && !Number.isNaN(Number(v))) return Number(v);
  return null;
}

/** Coverage/summary entry có "lệch" không (fail-loud): key chứa missing/mismatch và > 0. */
function isDiscrepancy(key: string, v: unknown): boolean {
  const n = asNumber(v);
  if (n == null || n <= 0) return false;
  const k = key.toLowerCase();
  return k.includes("missing") || k.includes("mismatch") || k.includes("unmatched") || k.includes("diff");
}

function KeyVals({ obj }: { obj: Record<string, unknown> }) {
  const entries = Object.entries(obj || {});
  if (entries.length === 0) return <p className="text-sm text-muted">{t(MSG.noData)}</p>;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      {entries.map(([k, v]) => {
        const bad = isDiscrepancy(k, v);
        return (
          <div key={k} className="rounded-xl border border-line bg-card-2 px-3 py-2">
            <div className="text-xs text-muted">{k}</div>
            <div className={bad ? "font-semibold text-status-err" : "font-semibold text-ink"}>
              {typeof v === "object" ? JSON.stringify(v) : String(v)}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function TrustReconciliation({ runId }: { runId: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["reconciliation", runId],
    queryFn: () => api.getReconciliation(runId, { page_size: 50 }),
  });

  if (isLoading) return <Spinner label={t(MSG.loading)} />;
  // 404/lỗi → coi như chưa có đối soát cho run này (fail-safe, không chặn xem kết quả).
  if (error) return null;
  if (!data) return null;

  // Workflow without reconciliation ("not_available"): no card at all (#2278); building/failed stay visible.
  // Quy trình không bật đối soát: không vẽ thẻ; đang tính hoặc lỗi vẫn hiện để không giấu lỗi.
  if (data.projection_status === "not_available") return null;

  if (data.projection_status !== "ready") {
    const msg = data.projection_status === "building" ? t(MSG.building) : t(MSG.failed);
    return (
      <Card>
        <h2 className="mb-1 font-semibold text-ink">{t(MSG.heading)}</h2>
        <p className="text-sm text-muted">{msg}</p>
      </Card>
    );
  }

  // Fail-loud: quét mọi coverage/summary tìm lệch.
  const hasDiscrepancy = data.reconciliations.some((r) =>
    Object.entries({ ...r.summary, ...r.coverage }).some(([k, v]) => isDiscrepancy(k, v)),
  );

  return (
    <Card>
      <div className="mb-3 flex items-center gap-2">
        <h2 className="font-semibold text-ink">{t(MSG.heading)}</h2>
        {hasDiscrepancy ? (
          <Badge className="bg-status-err-bg text-status-err">{t(MSG.discrepancy)}</Badge>
        ) : (
          <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.match)}</Badge>
        )}
      </div>

      {hasDiscrepancy && (
        <div className="mb-4 rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err" role="alert">
          {t(MSG.alert)}
        </div>
      )}

      <div className="flex flex-col gap-4">
        {data.reconciliations.map((r) => (
          <div key={r.step_id}>
            <div className="mb-2 text-sm font-medium text-ink">{t(MSG.step, { id: r.step_id })}</div>
            <div className="mb-2">
              <div className="mb-1 text-xs uppercase tracking-wide text-muted">{t(MSG.summary)}</div>
              <KeyVals obj={r.summary} />
            </div>
            <div>
              <div className="mb-1 text-xs uppercase tracking-wide text-muted">{t(MSG.coverage)}</div>
              <KeyVals obj={r.coverage} />
            </div>
          </div>
        ))}
      </div>

      {data.rows.length > 0 && (
        <div className="mt-4">
          <div className="mb-1 text-xs uppercase tracking-wide text-muted">
            {t(MSG.provenance, { n: data.rows.length })}
          </div>
          <ProvenanceTable rows={data.rows} />
        </div>
      )}
    </Card>
  );
}

function ProvenanceTable({ rows }: { rows: Record<string, unknown>[] }) {
  const cols = Array.from(new Set(rows.flatMap((r) => Object.keys(r)))).slice(0, 8);
  return (
    <div className="scrollbar-ui overflow-x-auto rounded-xl border border-line">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line bg-card-2">
            {cols.map((c) => (
              <th key={c} className="px-3 py-2 text-left text-xs font-semibold uppercase text-muted">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody data-i18n="user-content">
          {rows.slice(0, 50).map((r, i) => (
            <tr key={i} className="border-b border-line-soft">
              {cols.map((c) => (
                <td key={c} className="px-3 py-1.5 text-ink">
                  {typeof r[c] === "object" ? JSON.stringify(r[c]) : String(r[c] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
