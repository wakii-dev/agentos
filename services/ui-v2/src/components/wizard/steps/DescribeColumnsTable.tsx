import { useState } from "react";
import { Maximize2 } from "lucide-react";
import { Button, Card } from "@/components/ui";
import type { DescribeColumn, DeriveColumnSource } from "@/lib/types";
import { CalculationEditorDialog } from "@/components/wizard/steps/CalculationEditorDialog";

/**
 * Bước 3.1/3.2 — bảng MÔ TẢ BẰNG LỜI (spec §g.1), EDITABLE. Mỗi cột output:
 *  • Nguồn dữ liệu: chip {file › col}, THÊM (＋ chọn từ available) / XÓA (×) — 1 cột có thể tính
 *    từ nhiều cột/nhiều nguồn.
 *  • Cách tính: mô tả bằng lời (sửa được).
 * KHÔNG công thức, KHÔNG verify (verify dời xuống 3.3). Sửa xong → 3.3 gửi cột đã chốt cho LLM
 * sinh đội (build-from-columns).
 */
export function DescribeColumnsTable({
  columns,
  available,
  onChange,
  disabled = false,
}: {
  columns: DescribeColumn[];
  available: DeriveColumnSource[];
  onChange: (next: DescribeColumn[]) => void;
  disabled?: boolean;
}) {
  // Cột đang mở picker "thêm nguồn" (click ＋ mới hiện dropdown, không để select dài luôn-hiện).
  const [openIdx, setOpenIdx] = useState<number | null>(null);
  const [showFullEditor, setShowFullEditor] = useState(false);

  const patch = (idx: number, next: Partial<DescribeColumn>) =>
    onChange(columns.map((c, i) => (i === idx ? { ...c, ...next } : c)));

  const addSource = (idx: number, key: string) => {
    if (!key) return;
    const [file, col] = key.split("\u0000");
    const cur = columns[idx].sources;
    if (cur.some((s) => s.file === file && s.col === col)) return;
    patch(idx, { sources: [...cur, { file, col }] });
  };
  const removeSource = (idx: number, si: number) =>
    patch(idx, { sources: columns[idx].sources.filter((_, i) => i !== si) });

  return (
    <Card className="mb-4">
      <div className="mb-1 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h3 className="font-semibold text-ink">🧩 Cách tính từng cột kết quả</h3>
        <Button
          type="button"
          variant="ghost"
          className="self-start sm:self-auto"
          disabled={disabled}
          onClick={() => setShowFullEditor(true)}
        >
          <Maximize2 className="h-4 w-4" aria-hidden="true" />
          Xem &amp; chỉnh sửa đầy đủ
        </Button>
      </div>
      <p className="mb-3 text-sm text-muted">
        Trợ lý mô tả cách tính từng cột. Chỉnh nguồn (thêm/xóa cột) và mô tả cho đúng ý — rồi bấm
        “Tạo nhân viên số”. Chưa chạy/đối chiếu ở bước này.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[960px] table-fixed border-collapse text-sm">
          <colgroup>
            <col className="w-[18%]" />
            <col className="w-[32%]" />
            <col className="w-[50%]" />
          </colgroup>
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-muted">
              <th className="border-b border-line py-2 pr-3">Cột kết quả</th>
              <th className="border-b border-line py-2 pr-3">Nguồn dữ liệu</th>
              <th className="border-b border-line py-2">Cách tính</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c, idx) => (
              <tr key={c.output_col}>
                <td className="border-b border-line-soft py-2 pr-3 align-top">
                  <code className="rounded bg-card-2 px-1.5 py-0.5 text-xs text-ink">{c.output_col}</code>
                </td>
                <td className="border-b border-line-soft py-2 pr-3 align-top">
                  <div className="flex flex-wrap items-center gap-1">
                    {c.sources.map((s, si) => (
                      <span key={`${s.file}-${s.col}-${si}`} className="inline-flex items-center gap-1 rounded-full bg-card-2 px-2 py-0.5 text-xs text-ink">
                        {s.file} › {s.col}
                        {!disabled && (
                          <button
                            type="button"
                            className="text-muted hover:text-status-err"
                            aria-label={`Bỏ nguồn ${s.file} ${s.col}`}
                            onClick={() => removeSource(idx, si)}
                          >
                            ×
                          </button>
                        )}
                      </span>
                    ))}
                    {!disabled && (openIdx === idx ? (
                      <select
                        autoFocus
                        className="rounded-lg border border-line bg-card px-1.5 py-0.5 text-xs text-ink focus:border-accent focus:outline-none"
                        value=""
                        aria-label={`Thêm nguồn cho ${c.output_col}`}
                        onBlur={() => setOpenIdx(null)}
                        onChange={(e) => { addSource(idx, e.target.value); setOpenIdx(null); }}
                      >
                        <option value="">— chọn cột nguồn —</option>
                        {available
                          .filter((a) => !c.sources.some((s) => s.file === a.file && s.col === a.col))
                          .map((a) => (
                            <option key={`${a.file}\u0000${a.col}`} value={`${a.file}\u0000${a.col}`}>
                              {a.file} › {a.col}
                            </option>
                          ))}
                      </select>
                    ) : (
                      <button
                        type="button"
                        className="grid h-6 w-6 place-items-center rounded-full border border-dashed border-line text-muted hover:border-accent hover:text-accent"
                        aria-label={`Thêm nguồn cho ${c.output_col}`}
                        title="Thêm nguồn"
                        onClick={() => setOpenIdx(idx)}
                      >
                        ＋
                      </button>
                    ))}
                  </div>
                </td>
                <td className="border-b border-line-soft py-2 align-top">
                  <textarea
                    rows={3}
                    className="w-full resize-y rounded-xl border border-line bg-card px-3 py-2 text-sm leading-6 text-ink placeholder:text-muted focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60"
                    value={c.description}
                    disabled={disabled}
                    placeholder="Mô tả cách tính cột này…"
                    onChange={(e) => patch(idx, { description: e.target.value })}
                    aria-label={`Cách tính ${c.output_col}`}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {showFullEditor && (
        <CalculationEditorDialog
          columns={columns}
          onClose={() => setShowFullEditor(false)}
          onSave={(next) => {
            onChange(next);
            setShowFullEditor(false);
          }}
        />
      )}
    </Card>
  );
}
