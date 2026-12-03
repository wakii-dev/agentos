/**
 * Ô tệp của form chạy quy trình. Ô khai `"stored": true` mà đã có mẫu lưu (spec
 * `hr-12-bhxh-decrease-resigned` R-11) thì KHÔNG bắt buộc chọn tệp: form hiện "Đang dùng mẫu
 * đã lưu (phiên bản N, ngày …)" và cho tải tệp khác dùng cho riêng lượt này. Tên tệp mẫu kèm nút
 * xem trước / tải về (spec `hr-bhxh-worker-consolidation` R-10, `StoredTemplateActions`).
 *
 * Ô khai `"sample": true` đã có file mẫu (spec `run-input-sample-file` R-4) ⇒ nút "Tải file mẫu"
 * (kèm tên tệp) tải bản mới nhất qua link ký sẵn (`useFileDownload`, route `?role=sample`). File
 * mẫu KHÔNG thay cho tệp của lượt chạy (R-3): ô vẫn bắt buộc như thường. Mọi ô tệp hiện `note`
 * của ô (R-6) — nối với ô chọn tệp bằng `aria-describedby`.
 *
 * Form mở từ ca cũ (spec run-rerun R-2): `reusedNames` ⇒ "Dùng lại tệp của ca trước: …" cho tới khi
 * người dùng chọn tệp mới. `error` (vd `file_missing`, R-7) hiện ngay dưới ô.
 */
import { SampleDownloadButton } from "@/components/runs/SampleDownloadButton";
import { StoredTemplateActions } from "@/components/runs/StoredTemplateActions";
import { Field } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { inputTypeLabel } from "@/lib/labels";
import { defineMessages, t, tNode } from "@/lib/i18n";
import type { WorkflowInput } from "@/lib/types";
import type { StoredTemplateVersion } from "@/lib/workflowTemplatesApi";
import { acceptedFileTypes, isMultiFileInput } from "@/pages/workflowRunInputs";

const MSG = defineMessages({
  uploading: { id: "work.workflows.run.uploading", defaultMessage: "Đang tải tệp lên…", description: "Đang tải tệp lên" },
  uploaded: { id: "work.workflows.run.uploaded", defaultMessage: "Đã tải lên {n, plural, other {# tệp}}.", description: "Đã tải lên n tệp; {n} = số tệp (plural)" },
  usingStored: { id: "work.workflows.run.using-stored", defaultMessage: "Đang dùng mẫu đã lưu (phiên bản {version}, ngày {date}).", description: "Ô tệp có mẫu cố định: lượt chạy dùng mẫu đã lưu; {version} = số phiên bản, {date} = ngày lưu" },
  overrideHint: { id: "work.workflows.run.override-hint", defaultMessage: "Không cần chọn tệp. Chỉ chọn khi muốn dùng tệp khác cho riêng lượt chạy này; tiêu đề tệp phải giống mẫu đã lưu.", description: "Gợi ý dưới ô tệp có mẫu cố định" },
  overrideUsed: { id: "work.workflows.run.override-used", defaultMessage: "Lượt này dùng tệp vừa tải lên thay cho mẫu đã lưu.", description: "Đã chọn tệp khác cho riêng lượt chạy, thay cho mẫu đã lưu" },
  sampleDownload: { id: "work.workflows.run.sample-download", defaultMessage: "Tải file mẫu", description: "Nút tải file mẫu của ô tệp ở form chạy (file mẫu chỉ để tham khảo, không phải dữ liệu lượt chạy)" },
  reused: { id: "work.workflows.run.reused-file", defaultMessage: "Dùng lại tệp của ca trước: {names}", description: "Ô tệp của form mở từ ca cũ: lượt chạy dùng lại tệp đã tải của ca đó (spec run-rerun R-2); {names} = tên tệp" },
  sampleDownloadLabel: { id: "work.workflows.run.sample-download-label", defaultMessage: "Tải file mẫu {name}", description: "Nhãn a11y nút tải file mẫu; {name} = tên tệp mẫu" },
});

export interface RunFileFieldProps {
  input: WorkflowInput;
  /** Mẫu đã lưu mới nhất của ô (chỉ ô `stored`); `null`/vắng ⇒ ô tệp như thường. */
  stored?: StoredTemplateVersion | null;
  /** File mẫu mới nhất cho người chạy tải về (chỉ ô `sample`); `null`/vắng ⇒ không có nút. KHÔNG bỏ `required`. */
  sample?: StoredTemplateVersion | null;
  uploaded?: string | string[];
  /** Tên tệp của ca cũ đang được dùng lại (khoá trong `uploaded` vẫn là của ca cũ). */
  reusedNames?: string[];
  /** Lỗi của ô (server `422`, vd tệp của ca trước không còn). */
  error?: string | null;
  uploading: boolean;
  disabled: boolean;
  onFiles: (files: FileList | null) => void;
}

export function RunFileField({
  input, stored, sample, uploaded, reusedNames, error, uploading, disabled, onFiles,
}: RunFileFieldProps) {
  const id = `run-${input.name}`;
  const noteId = `${id}-note`;
  const errorId = `${id}-error`;
  const note = typeof input.note === "string" ? input.note.trim() : "";
  const describedBy = [note ? noteId : null, error ? errorId : null].filter(Boolean).join(" ") || undefined;
  const count = uploaded === undefined ? 0 : Array.isArray(uploaded) ? uploaded.length : 1;
  return (
    <Field id={id} label={input.label || input.name} hint={stored ? t(MSG.overrideHint) : inputTypeLabel(input.type)}>
      <div className="space-y-1">
        {note && <p id={noteId} className="whitespace-pre-line text-xs text-muted" data-i18n="user-content">{note}</p>}
        {sample?.workflow_id && (
          <SampleDownloadButton workflowId={sample.workflow_id} version={sample} label={t(MSG.sampleDownload)}
            ariaLabel={t(MSG.sampleDownloadLabel, { name: sample.filename })} testId={`sample-download-${sample.input_name}`} />
        )}
        {stored && (
          <p className="rounded-xl bg-status-info-bg px-3 py-2 text-sm text-ink" role="status">
            {count > 0 ? t(MSG.overrideUsed) : t(MSG.usingStored, { version: stored.version, date: fmtDateTime(stored.uploaded_at) })}
          </p>
        )}
        {stored?.workflow_id && <StoredTemplateActions workflowId={stored.workflow_id} version={stored} />}
        <input
          id={id}
          type="file"
          multiple={isMultiFileInput(input)}
          accept={acceptedFileTypes(input) ?? (stored ? ".xlsx" : undefined)}
          required={!!input.required && !stored && count === 0}
          aria-describedby={describedBy}
          aria-invalid={error ? true : undefined}
          disabled={disabled}
          onChange={(event) => {
            onFiles(event.target.files);
            event.target.value = "";
          }}
          className="block w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
        />
        {uploading && <p className="text-xs text-muted">{t(MSG.uploading)}</p>}
        {count > 0 && (reusedNames && reusedNames.length > 0
          ? <p className="text-xs text-status-ok">{tNode(MSG.reused, { names: <span data-i18n="user-content">{reusedNames.join(", ")}</span> })}</p>
          : <p className="text-xs text-status-ok">{t(MSG.uploaded, { n: count })}</p>)}
        {error && <p id={errorId} className="text-xs text-status-err" role="alert">{error}</p>}
      </div>
    </Field>
  );
}
