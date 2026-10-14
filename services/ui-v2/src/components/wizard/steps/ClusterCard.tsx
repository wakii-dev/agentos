import { Card, Badge } from "@/components/ui";
import type { ClusterReason, DiscrepancyCluster } from "@/lib/types";

/**
 * Thẻ một nhóm lệch (golden diff cluster) — bước 3. Nhãn map theo reason_code (ui-v2 KHÔNG
 * dùng react-intl nên bỏ message_key). Hiển thị bằng chứng + vài dòng lệch + đề xuất sửa.
 * Áp dụng đề xuất tự động = op-chain edit (OQ-1) → hiện dạng thông tin, chưa mở nút áp dụng.
 */
const REASON_LABEL: Record<ClusterReason, string> = {
  systematic_ratio: "Lệch đều theo tỉ lệ",
  unmatched_key: "Chưa ghép được khóa",
  tolerance: "Lệch trong biên cho phép",
};

export function ClusterCard({ cluster }: { cluster: DiscrepancyCluster }) {
  const ev = cluster.evidence ?? {};
  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Badge className="bg-status-warn-bg text-status-warn">{REASON_LABEL[cluster.reason_code] ?? cluster.reason_code}</Badge>
        <span className="text-sm text-muted">{cluster.rows?.length ?? 0} dòng</span>
      </div>

      <div className="mb-2 text-sm text-ink">{evidenceText(cluster)}</div>

      {cluster.rows?.length > 0 && (
        <div className="mb-3 flex flex-col gap-1 text-xs text-muted">
          {cluster.rows.slice(0, 3).map((r, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              {r.col && <code className="rounded bg-card-2 px-1.5 py-0.5 text-ink">{r.col}</code>}
              {r.key && <span>{JSON.stringify(r.key)}</span>}
              {r.expected !== undefined && <span>mong muốn {String(r.expected)}</span>}
              {r.actual !== undefined && <span>· thực tế {String(r.actual)}</span>}
            </div>
          ))}
          {(cluster.rows.length ?? 0) > 3 && <span>… và {cluster.rows.length - 3} dòng cùng kiểu.</span>}
        </div>
      )}

      <div className="flex flex-col gap-2 rounded-xl bg-status-info-bg px-4 py-3">
        <span className="text-sm text-ink">💡 Đề xuất: {suggestionText(cluster, ev)}</span>
        <span className="text-xs text-muted">
          Tự động áp dụng đề xuất sẽ có ở bản sau — hiện bạn có thể quay lại điều chỉnh dữ liệu/mô tả.
        </span>
      </div>
    </Card>
  );
}

function evidenceText(c: DiscrepancyCluster): string {
  const ev = c.evidence ?? {};
  if (c.reason_code === "systematic_ratio") {
    const ratio = typeof ev.ratio === "number" ? ev.ratio : undefined;
    const col = typeof ev.column === "string" ? ev.column : "";
    return ratio !== undefined
      ? `Cột ${col}: các dòng lệch đều theo tỉ lệ ≈ ${(ratio * 100).toFixed(1)}%.`
      : `Cột ${col}: lệch đều theo một tỉ lệ.`;
  }
  if (c.reason_code === "unmatched_key") {
    const miss = Number(ev.missing_count ?? 0);
    const extra = Number(ev.extra_count ?? 0);
    return `Thiếu ${miss} dòng, dư ${extra} dòng — chưa ghép được giữa hai nguồn.`;
  }
  if (c.reason_code === "tolerance") {
    const col = typeof ev.column === "string" ? ev.column : "";
    return `Cột ${col}: lệch nhỏ vượt ngưỡng hiện tại.`;
  }
  return "";
}

function suggestionText(c: DiscrepancyCluster, ev: Record<string, unknown>): string {
  if (c.reason_code === "systematic_ratio") return "trừ/nhân theo tỉ lệ trước khi so (vd phí giao dịch).";
  if (c.reason_code === "unmatched_key") return "ghép khóa giữa hai nguồn (tên cột khác nhau).";
  if (c.reason_code === "tolerance") {
    const t = ev.max_delta;
    return typeof t === "number" ? `nới ngưỡng sai số lên ~${t}.` : "nới ngưỡng sai số.";
  }
  return "điều chỉnh cách tính.";
}
