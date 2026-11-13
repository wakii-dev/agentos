import { useState } from "react";
import { Card, Badge, Button, Field, TextInput } from "@/components/ui";
import type { VerifyCluster } from "@/lib/types";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";

const MSG = defineMessages({
  reasonRatio: { id: "teach.verify-cluster-card.reason-ratio", defaultMessage: "Lệch đều theo tỉ lệ", description: "Nhãn nhóm lệch: lệch đều theo một tỉ lệ" },
  reasonKey: { id: "teach.verify-cluster-card.reason-key", defaultMessage: "Chưa ghép được khóa", description: "Nhãn nhóm lệch: không ghép được khóa giữa hai nguồn" },
  reasonTolerance: { id: "teach.verify-cluster-card.reason-tolerance", defaultMessage: "Lệch trong biên cho phép", description: "Nhãn nhóm lệch: lệch nhỏ quanh ngưỡng sai số" },
  reasonDateFormat: { id: "teach.verify-cluster-card.reason-date-format", defaultMessage: "Cột thời gian chưa có định dạng ngày", description: "Nhãn lỗi dựng: cột thời gian thiếu định dạng ngày" },
  reasonUnresolved: { id: "teach.verify-cluster-card.reason-unresolved", defaultMessage: "Phụ thuộc bước phía trên bị lỗi", description: "Nhãn lỗi dựng: bước phía trước bị lỗi" },
  reasonOpError: { id: "teach.verify-cluster-card.reason-op-error", defaultMessage: "Bước xử lý gặp lỗi", description: "Nhãn lỗi dựng: một bước xử lý lỗi" },
  reasonReportFormat: { id: "teach.verify-cluster-card.reason-report-format", defaultMessage: "Định dạng file xuất chưa hợp lệ", description: "Nhãn lỗi dựng: định dạng file xuất không hợp lệ" },
  rows: { id: "teach.verify-cluster-card.rows", defaultMessage: "{n} dòng", description: "Số dòng trong nhóm cần sửa" },
  affected: { id: "teach.verify-cluster-card.affected", defaultMessage: "Ảnh hưởng cột:", description: "Nhãn trước danh sách cột bị ảnh hưởng" },
  expected: { id: "teach.verify-cluster-card.expected", defaultMessage: "mong muốn {value}", description: "Giá trị mong muốn của dòng lệch" },
  actual: { id: "teach.verify-cluster-card.actual", defaultMessage: "· thực tế {value}", description: "Giá trị thực tế của dòng lệch; giữ dấu chấm giữa ở đầu" },
  more: { id: "teach.verify-cluster-card.more", defaultMessage: "… và {n} dòng cùng kiểu.", description: "Còn thêm n dòng cùng kiểu không hiện" },
  manualFix: { id: "teach.verify-cluster-card.manual-fix", defaultMessage: "Chưa tự sửa được — bấm “Sửa lại cách tính” bên dưới để chỉnh nguồn/mô tả rồi tạo lại.", description: "Khi không có cách tự sửa; nhắc tên nút Sửa lại cách tính" },
  filename: { id: "teach.verify-cluster-card.filename", defaultMessage: "Tên file", description: "Nhãn ô tên file báo cáo khi sửa định dạng" },
  apply: { id: "teach.verify-cluster-card.apply", defaultMessage: "Áp dụng gợi ý", description: "Nút áp dụng gợi ý sửa" },
  applying: { id: "teach.verify-cluster-card.applying", defaultMessage: "Đang áp dụng…", description: "Nút khi đang áp dụng gợi ý" },
  applyHint: { id: "teach.verify-cluster-card.apply-hint", defaultMessage: "Áp xong sẽ đối chiếu lại ngay — không dựng lại từ đầu.", description: "Ghi chú cạnh nút áp dụng gợi ý" },
});

/**
 * 3.4/3.4b (§h/§i) — thẻ một nhóm cần sửa SAU khi "Tạo trợ lý", kèm giải pháp click được.
 * Dùng cho CẢ:
 *  - blocker (§i): lỗi BUILD (op không chạy được, vd cột ngày dạng chữ) — hiện trước.
 *  - mismatch (§h): lệch giá trị verify (systematic_ratio/tolerance/…).
 * Ưu tiên: suggested_fix.options (nút CLICK) > ô nhập (requires_user_input) > áp thẳng.
 * op="" (không tự sửa được) → chỉ hiện message + hướng dẫn dùng "Sửa lại cách tính".
 */
const REASON_LABEL: Record<string, MessageDescriptor> = {
  // mismatch (§h)
  systematic_ratio: MSG.reasonRatio,
  unmatched_key: MSG.reasonKey,
  tolerance: MSG.reasonTolerance,
  // blocker (§i)
  date_format_needed: MSG.reasonDateFormat,
  unresolved_input: MSG.reasonUnresolved,
  op_error: MSG.reasonOpError,
  report_format_needed: MSG.reasonReportFormat,
};

export function VerifyClusterCard({
  cluster,
  applying,
  onApply,
}: {
  cluster: VerifyCluster;
  applying: boolean;
  onApply: (params?: Record<string, unknown>) => void;
}) {
  const fix = cluster.suggested_fix;
  const hasOptions = !!fix?.options && fix.options.length > 0;
  const needsInput = !!fix?.requires_user_input && !hasOptions;
  const autoFixable = !!fix?.op; // op="" → không có cách tự sửa (chỉ quay lại chỉnh tay)
  const [params, setParams] = useState<Record<string, string>>(() => seedParams(fix?.params));
  const [reportFilename, setReportFilename] = useState(() => String(fix?.params?.filename ?? "Bao_cao.xlsx"));
  const isReportFormatFix = fix?.op === "set_report_format";

  const label = enumLabel(REASON_LABEL, cluster.reason_code, "REASON_LABEL");
  const isBlocker = cluster.kind === "blocker";

  return (
    <Card className="mb-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Badge wrap className={isBlocker ? "bg-status-err-bg text-status-err" : "bg-status-warn-bg text-status-warn"} title={enumTitle(cluster.reason_code)}>{label}</Badge>
        {cluster.rows?.length > 0 && <span className="text-sm text-muted">{t(MSG.rows, { n: cluster.rows.length })}</span>}
      </div>

      {cluster.message && <div className="mb-2 text-sm text-ink">{cluster.message}</div>}

      {cluster.affected_columns && cluster.affected_columns.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-1 text-xs text-muted">
          <span>{t(MSG.affected)}</span>
          {cluster.affected_columns.map((c) => (
            <code key={c} className="rounded bg-card-2 px-1.5 py-0.5 text-ink" data-i18n="user-content">{c}</code>
          ))}
        </div>
      )}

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
          {cluster.rows.length > 3 && <span>{t(MSG.more, { n: cluster.rows.length - 3 })}</span>}
        </div>
      )}

      {!autoFixable ? (
        <div className="rounded-xl bg-status-info-bg px-4 py-3 text-xs text-muted">
          {t(MSG.manualFix)}
        </div>
      ) : (
        <div className="flex flex-col gap-3 rounded-xl bg-status-info-bg px-4 py-3">
          {hasOptions ? (
            <div className="flex flex-col gap-2">
              {fix?.input_hint && <span className="text-xs text-muted">{fix.input_hint}</span>}
              {isReportFormatFix && (
                <Field label={t(MSG.filename)} id={`fix-${cluster.cluster_id}-filename`}>
                  <TextInput id={`fix-${cluster.cluster_id}-filename`} value={reportFilename} disabled={applying}
                    onChange={(e) => setReportFilename(e.target.value)} />
                </Field>
              )}
              <div className="flex flex-wrap gap-2">
                {fix!.options!.map((opt, i) => (
                  <Button
                    key={i}
                    variant="ghost"
                    disabled={applying}
                    onClick={() => onApply({ ...(fix?.params ?? {}), ...opt.params,
                      ...(isReportFormatFix ? { filename: reportFilename } : {}) })}
                  >
                    {opt.label}
                  </Button>
                ))}
              </div>
            </div>
          ) : needsInput ? (
            <div className="flex flex-col gap-3">
              {fix?.input_hint && <span className="text-xs text-muted">{fix.input_hint}</span>}
              {Object.keys(params).map((k) => (
                <Field key={k} label={k} id={`fix-${cluster.cluster_id}-${k}`}>
                  <TextInput
                    id={`fix-${cluster.cluster_id}-${k}`}
                    value={params[k]}
                    disabled={applying}
                    onChange={(e) => setParams((p) => ({ ...p, [k]: e.target.value }))}
                  />
                </Field>
              ))}
              <ApplyRow applying={applying} onApply={() => onApply(mergeParams(fix?.params, params))} />
            </div>
          ) : (
            <ApplyRow applying={applying} onApply={() => onApply()} />
          )}
        </div>
      )}
    </Card>
  );
}

function ApplyRow({ applying, onApply }: { applying: boolean; onApply: () => void }) {
  return (
    <div className="flex items-center gap-3">
      <Button disabled={applying} onClick={onApply}>
        {t(applying ? MSG.applying : MSG.apply)}
      </Button>
      <span className="text-xs text-muted">{t(MSG.applyHint)}</span>
    </div>
  );
}

/** suggested_fix.params → seed dạng string cho input (chỉ key top-level; giá trị non-string JSON-hóa). */
function seedParams(params: Record<string, unknown> | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(params ?? {})) {
    out[k] = typeof v === "string" ? v : v === null || v === undefined ? "" : JSON.stringify(v);
  }
  return out;
}

/** Ghép params user nhập lại vào shape gốc — giữ kiểu số/bool/JSON nếu giá trị gốc là vậy. */
function mergeParams(
  original: Record<string, unknown> | undefined,
  edited: Record<string, string>,
): Record<string, unknown> {
  const out: Record<string, unknown> = { ...(original ?? {}) };
  for (const [k, raw] of Object.entries(edited)) {
    out[k] = coerce(raw, (original ?? {})[k]);
  }
  return out;
}

/** Ép raw string về kiểu của giá trị gốc (number/boolean/object) để không corrupt param. */
function coerce(raw: string, orig: unknown): unknown {
  if (typeof orig === "number") {
    const n = Number(raw);
    return Number.isFinite(n) ? n : raw;
  }
  if (typeof orig === "boolean") return raw === "true";
  if (orig !== null && typeof orig === "object") {
    try {
      return JSON.parse(raw);
    } catch {
      return raw;
    }
  }
  return raw;
}
