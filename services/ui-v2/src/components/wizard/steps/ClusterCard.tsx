import { Card, Badge } from "@/components/ui";
import type { ClusterReason, DiscrepancyCluster } from "@/lib/types";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";

/**
 * Thẻ một nhóm lệch (golden diff cluster) — bước 3. Nhãn map theo reason_code (ui-v2 KHÔNG
 * dùng react-intl nên bỏ message_key). Hiển thị bằng chứng + vài dòng lệch + đề xuất sửa.
 * Áp dụng đề xuất tự động = op-chain edit (OQ-1) → hiện dạng thông tin, chưa mở nút áp dụng.
 */
const MSG = defineMessages({
  reasonRatio: { id: "teach.cluster-card.reason-ratio", defaultMessage: "Lệch đều theo tỉ lệ", description: "Nhãn nhóm lệch: các dòng lệch đều theo một tỉ lệ" },
  reasonKey: { id: "teach.cluster-card.reason-key", defaultMessage: "Chưa ghép được khóa", description: "Nhãn nhóm lệch: không ghép được khóa giữa hai nguồn" },
  reasonTolerance: { id: "teach.cluster-card.reason-tolerance", defaultMessage: "Lệch trong biên cho phép", description: "Nhãn nhóm lệch: lệch nhỏ quanh ngưỡng sai số" },
  rows: { id: "teach.cluster-card.rows", defaultMessage: "{n} dòng", description: "Số dòng trong nhóm lệch" },
  expected: { id: "teach.cluster-card.expected", defaultMessage: "mong muốn {value}", description: "Giá trị mong muốn của một dòng lệch; {value} = dữ liệu người dùng" },
  actual: { id: "teach.cluster-card.actual", defaultMessage: "· thực tế {value}", description: "Giá trị thực tế của dòng lệch; giữ dấu chấm giữa ở đầu" },
  more: { id: "teach.cluster-card.more", defaultMessage: "… và {n} dòng cùng kiểu.", description: "Còn thêm n dòng lệch cùng kiểu không hiện" },
  suggestion: { id: "teach.cluster-card.suggestion", defaultMessage: "💡 Đề xuất: {text}", description: "Dòng đề xuất sửa; {text} = câu đề xuất" },
  autoLater: { id: "teach.cluster-card.auto-later", defaultMessage: "Tự động áp dụng đề xuất sẽ có ở bản sau — hiện bạn có thể quay lại điều chỉnh dữ liệu/mô tả.", description: "Ghi chú: chưa có nút áp dụng đề xuất tự động" },
  evRatio: { id: "teach.cluster-card.evidence-ratio", defaultMessage: "Cột {col}: các dòng lệch đều theo tỉ lệ ≈ {pct}%.", description: "Bằng chứng lệch theo tỉ lệ; {col} tên cột, {pct} phần trăm" },
  evRatioNoValue: { id: "teach.cluster-card.evidence-ratio-no-value", defaultMessage: "Cột {col}: lệch đều theo một tỉ lệ.", description: "Bằng chứng lệch theo tỉ lệ khi không có giá trị tỉ lệ" },
  evKey: { id: "teach.cluster-card.evidence-key", defaultMessage: "Thiếu {miss} dòng, dư {extra} dòng — chưa ghép được giữa hai nguồn.", description: "Bằng chứng không ghép được khóa: số dòng thiếu/dư" },
  evTolerance: { id: "teach.cluster-card.evidence-tolerance", defaultMessage: "Cột {col}: lệch nhỏ vượt ngưỡng hiện tại.", description: "Bằng chứng lệch nhỏ vượt ngưỡng sai số" },
  sugRatio: { id: "teach.cluster-card.suggest-ratio", defaultMessage: "trừ/nhân theo tỉ lệ trước khi so (vd phí giao dịch).", description: "Đề xuất cho lệch theo tỉ lệ (viết thường, nối sau 'Đề xuất:')" },
  sugKey: { id: "teach.cluster-card.suggest-key", defaultMessage: "ghép khóa giữa hai nguồn (tên cột khác nhau).", description: "Đề xuất cho lệch khóa (viết thường)" },
  sugToleranceValue: { id: "teach.cluster-card.suggest-tolerance-value", defaultMessage: "nới ngưỡng sai số lên ~{value}.", description: "Đề xuất nới ngưỡng sai số lên giá trị cụ thể" },
  sugTolerance: { id: "teach.cluster-card.suggest-tolerance", defaultMessage: "nới ngưỡng sai số.", description: "Đề xuất nới ngưỡng sai số (không có giá trị)" },
  sugDefault: { id: "teach.cluster-card.suggest-default", defaultMessage: "điều chỉnh cách tính.", description: "Đề xuất mặc định (viết thường)" },
});

const REASON_LABEL: Record<ClusterReason, MessageDescriptor> = {
  systematic_ratio: MSG.reasonRatio,
  unmatched_key: MSG.reasonKey,
  tolerance: MSG.reasonTolerance,
};

export function ClusterCard({ cluster }: { cluster: DiscrepancyCluster }) {
  const ev = cluster.evidence ?? {};
  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Badge wrap className="bg-status-warn-bg text-status-warn" title={enumTitle(cluster.reason_code)}>{enumLabel(REASON_LABEL, cluster.reason_code, "REASON_LABEL")}</Badge>
        <span className="text-sm text-muted">{t(MSG.rows, { n: cluster.rows?.length ?? 0 })}</span>
      </div>

      <div className="mb-2 text-sm text-ink">{evidenceText(cluster)}</div>

      {cluster.rows?.length > 0 && (
        <div className="mb-3 flex flex-col gap-1 text-xs text-muted">
          {cluster.rows.slice(0, 3).map((r, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              {r.col && <code className="rounded bg-card-2 px-1.5 py-0.5 text-ink" data-i18n="user-content">{r.col}</code>}
              {r.key && <span data-i18n="user-content">{JSON.stringify(r.key)}</span>}
              {r.expected !== undefined && <span data-i18n="user-content">{t(MSG.expected, { value: String(r.expected) })}</span>}
              {r.actual !== undefined && <span data-i18n="user-content">{t(MSG.actual, { value: String(r.actual) })}</span>}
            </div>
          ))}
          {(cluster.rows.length ?? 0) > 3 && <span>{t(MSG.more, { n: cluster.rows.length - 3 })}</span>}
        </div>
      )}

      <div className="flex flex-col gap-2 rounded-xl bg-status-info-bg px-4 py-3">
        <span className="text-sm text-ink">{t(MSG.suggestion, { text: suggestionText(cluster, ev) })}</span>
        <span className="text-xs text-muted">
          {t(MSG.autoLater)}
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
      ? t(MSG.evRatio, { col, pct: (ratio * 100).toFixed(1) })
      : t(MSG.evRatioNoValue, { col });
  }
  if (c.reason_code === "unmatched_key") {
    const miss = Number(ev.missing_count ?? 0);
    const extra = Number(ev.extra_count ?? 0);
    return t(MSG.evKey, { miss, extra });
  }
  if (c.reason_code === "tolerance") {
    const col = typeof ev.column === "string" ? ev.column : "";
    return t(MSG.evTolerance, { col });
  }
  return "";
}

function suggestionText(c: DiscrepancyCluster, ev: Record<string, unknown>): string {
  if (c.reason_code === "systematic_ratio") return t(MSG.sugRatio);
  if (c.reason_code === "unmatched_key") return t(MSG.sugKey);
  if (c.reason_code === "tolerance") {
    const delta = ev.max_delta;
    return typeof delta === "number" ? t(MSG.sugToleranceValue, { value: delta }) : t(MSG.sugTolerance);
  }
  return t(MSG.sugDefault);
}
