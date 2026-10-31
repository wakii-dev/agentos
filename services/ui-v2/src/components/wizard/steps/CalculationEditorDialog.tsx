import { useState } from "react";
import { Modal } from "@/components/sessions/Modal";
import { Button } from "@/components/ui";
import type { DescribeColumn } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.calculation-editor-dialog.title", defaultMessage: "Xem và chỉnh sửa đầy đủ cách tính", description: "Tiêu đề hộp thoại sửa toàn bộ mô tả cách tính các cột kết quả" },
  cancel: { id: "teach.calculation-editor-dialog.cancel", defaultMessage: "Hủy", description: "Nút đóng hộp thoại, bỏ thay đổi" },
  save: { id: "teach.calculation-editor-dialog.save", defaultMessage: "Lưu thay đổi", description: "Nút lưu các mô tả đã sửa" },
  intro: { id: "teach.calculation-editor-dialog.intro", defaultMessage: "Rà soát toàn bộ mô tả trước khi tạo nhân viên số. Mỗi thay đổi chỉ được áp dụng sau khi bạn bấm “Lưu thay đổi”.", description: "Hướng dẫn đầu hộp thoại; nhắc tên nút Lưu thay đổi" },
  outputCol: { id: "teach.calculation-editor-dialog.output-col", defaultMessage: "Cột kết quả", description: "Nhãn tên cột kết quả" },
  sources: { id: "teach.calculation-editor-dialog.sources", defaultMessage: "Nguồn dữ liệu", description: "Nhãn danh sách cột nguồn của cột kết quả" },
  noSource: { id: "teach.calculation-editor-dialog.no-source", defaultMessage: "Chưa chọn nguồn", description: "Khi cột kết quả chưa có cột nguồn" },
  formula: { id: "teach.calculation-editor-dialog.formula", defaultMessage: "Cách tính", description: "Nhãn ô mô tả cách tính của cột" },
  placeholder: { id: "teach.calculation-editor-dialog.placeholder", defaultMessage: "Mô tả đầy đủ cách tính cột này…", description: "Gợi ý trong ô mô tả cách tính" },
});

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
      title={t(MSG.title)}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button onClick={() => onSave(draft)}>{t(MSG.save)}</Button>
        </>
      }
    >
      <p className="mb-4 text-sm leading-6 text-muted">
        {t(MSG.intro)}
      </p>
      <div className="space-y-4">
        {draft.map((column, index) => (
          <section key={`${column.output_col}-${index}`} className="rounded-xl border border-line bg-card-2 p-4">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.outputCol)}</p>
                <code className="mt-1 inline-block rounded bg-card px-2 py-1 text-sm text-ink" data-i18n="user-content">
                  {column.output_col}
                </code>
              </div>
              <div className="sm:max-w-[60%] sm:text-right">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.sources)}</p>
                <div className="mt-1 flex flex-wrap gap-1 sm:justify-end">
                  {column.sources.length > 0 ? column.sources.map((source, sourceIndex) => (
                    <span
                      key={`${source.file}-${source.col}-${sourceIndex}`}
                      className="rounded-full bg-card px-2 py-1 text-xs text-ink"
                      data-i18n="user-content"
                    >
                      {source.file} › {source.col}
                    </span>
                  )) : <span className="text-sm text-muted">{t(MSG.noSource)}</span>}
                </div>
              </div>
            </div>
            <label
              htmlFor={`calculation-description-${index}`}
              className="mt-4 block text-sm font-semibold text-ink"
            >
              {t(MSG.formula)}
            </label>
            <textarea
              id={`calculation-description-${index}`}
              rows={5}
              value={column.description}
              onChange={(event) => patchDescription(index, event.target.value)}
              className="mt-1.5 w-full resize-y rounded-xl border border-line bg-card px-3 py-2.5 text-sm leading-6 text-ink placeholder:text-muted focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              placeholder={t(MSG.placeholder)}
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
