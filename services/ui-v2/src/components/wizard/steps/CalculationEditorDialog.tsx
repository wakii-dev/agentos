import { useState } from "react";
import { Modal } from "@/components/sessions/Modal";
import { Button } from "@/components/ui";
import type { DescribeColumn } from "@/lib/types";

export function CalculationEditorDialog({
  columns,
  onClose,
  onSave,
}: {
  columns: DescribeColumn[];
  onClose: () => void;
  onSave: (columns: DescribeColumn[]) => void;
}) {
  const [draft, setDraft] = useState(() => columns.map(copyColumn));

  const patchDescription = (index: number, description: string) => {
    setDraft((current) =>
      current.map((column, columnIndex) =>
        columnIndex === index ? { ...column, description } : column,
      ),
    );
  };

  return (
    <Modal
      open
      size="lg"
      title="Xem và chỉnh sửa đầy đủ cách tính"
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Hủy</Button>
          <Button onClick={() => onSave(draft)}>Lưu thay đổi</Button>
        </>
      }
    >
      <p className="mb-4 text-sm leading-6 text-muted">
        Rà soát toàn bộ mô tả trước khi tạo nhân viên số. Mỗi thay đổi chỉ được áp dụng sau khi bạn bấm
        “Lưu thay đổi”.
      </p>
      <div className="space-y-4">
        {draft.map((column, index) => (
          <section key={`${column.output_col}-${index}`} className="rounded-xl border border-line bg-card-2 p-4">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">Cột kết quả</p>
                <code className="mt-1 inline-block rounded bg-card px-2 py-1 text-sm text-ink">
                  {column.output_col}
                </code>
              </div>
              <div className="sm:max-w-[60%] sm:text-right">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">Nguồn dữ liệu</p>
                <div className="mt-1 flex flex-wrap gap-1 sm:justify-end">
                  {column.sources.length > 0 ? column.sources.map((source, sourceIndex) => (
                    <span
                      key={`${source.file}-${source.col}-${sourceIndex}`}
                      className="rounded-full bg-card px-2 py-1 text-xs text-ink"
                    >
                      {source.file} › {source.col}
                    </span>
                  )) : <span className="text-sm text-muted">Chưa chọn nguồn</span>}
                </div>
              </div>
            </div>
            <label
              htmlFor={`calculation-description-${index}`}
              className="mt-4 block text-sm font-semibold text-ink"
            >
              Cách tính
            </label>
            <textarea
              id={`calculation-description-${index}`}
              rows={5}
              value={column.description}
              onChange={(event) => patchDescription(index, event.target.value)}
              className="mt-1.5 w-full resize-y rounded-xl border border-line bg-card px-3 py-2.5 text-sm leading-6 text-ink placeholder:text-muted focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              placeholder="Mô tả đầy đủ cách tính cột này…"
            />
          </section>
        ))}
      </div>
    </Modal>
  );
}

function copyColumn(column: DescribeColumn): DescribeColumn {
  return { ...column, sources: column.sources.map((source) => ({ ...source })) };
}
