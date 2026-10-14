import { useState } from "react";
import { Card, Badge, Button, Field, TextInput } from "@/components/ui";
import type { VerifyCluster } from "@/lib/types";

/**
 * 3.4/3.4b (§h/§i) — thẻ một nhóm cần sửa SAU khi "Tạo trợ lý", kèm giải pháp click được.
 * Dùng cho CẢ:
 *  - blocker (§i): lỗi BUILD (op không chạy được, vd cột ngày dạng chữ) — hiện trước.
 *  - mismatch (§h): lệch giá trị verify (systematic_ratio/tolerance/…).
 * Ưu tiên: suggested_fix.options (nút CLICK) > ô nhập (requires_user_input) > áp thẳng.
 * op="" (không tự sửa được) → chỉ hiện message + hướng dẫn dùng "Sửa lại cách tính".
 */
const REASON_LABEL: Record<string, string> = {
  // mismatch (§h)
  systematic_ratio: "Lệch đều theo tỉ lệ",
  unmatched_key: "Chưa ghép được khóa",
  tolerance: "Lệch trong biên cho phép",
  // blocker (§i)
  date_format_needed: "Cột thời gian chưa có định dạng ngày",
  unresolved_input: "Phụ thuộc bước phía trên bị lỗi",
  op_error: "Bước xử lý gặp lỗi",
  report_format_needed: "Định dạng file xuất chưa hợp lệ",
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

  const label = REASON_LABEL[cluster.reason_code] ?? cluster.reason_code;
  const isBlocker = cluster.kind === "blocker";

  return (
    <Card className="mb-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Badge className={isBlocker ? "bg-status-err-bg text-status-err" : "bg-status-warn-bg text-status-warn"}>{label}</Badge>
        {cluster.rows?.length > 0 && <span className="text-sm text-muted">{cluster.rows.length} dòng</span>}
      </div>

      {cluster.message && <div className="mb-2 text-sm text-ink">{cluster.message}</div>}

      {cluster.affected_columns && cluster.affected_columns.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-1 text-xs text-muted">
          <span>Ảnh hưởng cột:</span>
          {cluster.affected_columns.map((c) => (
            <code key={c} className="rounded bg-card-2 px-1.5 py-0.5 text-ink">{c}</code>
          ))}
        </div>
      )}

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
          {cluster.rows.length > 3 && <span>… và {cluster.rows.length - 3} dòng cùng kiểu.</span>}
        </div>
      )}

      {!autoFixable ? (
        <div className="rounded-xl bg-status-info-bg px-4 py-3 text-xs text-muted">
          Chưa tự sửa được — bấm “Sửa lại cách tính” bên dưới để chỉnh nguồn/mô tả rồi tạo lại.
        </div>
      ) : (
        <div className="flex flex-col gap-3 rounded-xl bg-status-info-bg px-4 py-3">
          {hasOptions ? (
            <div className="flex flex-col gap-2">
              {fix?.input_hint && <span className="text-xs text-muted">{fix.input_hint}</span>}
              {isReportFormatFix && (
                <Field label="Tên file" id={`fix-${cluster.cluster_id}-filename`}>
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
        {applying ? "Đang áp dụng…" : "Áp dụng gợi ý"}
      </Button>
      <span className="text-xs text-muted">Áp xong sẽ đối chiếu lại ngay — không dựng lại từ đầu.</span>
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
