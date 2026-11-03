/**
 * Ô tệp của form chạy quy trình. Ô khai `"stored": true` mà đã có mẫu lưu (spec
 * `hr-12-bhxh-decrease-resigned` R-11) thì KHÔNG bắt buộc chọn tệp: form hiện "Đang dùng mẫu
 * đã lưu (phiên bản N, ngày …)" và cho tải tệp khác dùng cho riêng lượt này. Tên tệp mẫu kèm nút
 * xem trước / tải về (spec `hr-bhxh-worker-consolidation` R-10, `StoredTemplateActions`).
 */
import { StoredTemplateActions } from "@/components/runs/StoredTemplateActions";
import { Field } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { inputTypeLabel } from "@/lib/labels";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkflowInput } from "@/lib/types";
import type { StoredTemplateVersion } from "@/lib/workflowTemplatesApi";
import { acceptedFileTypes, isMultiFileInput } from "@/pages/workflowRunInputs";

const MSG = defineMessages({
  uploading: { id: "work.workflows.run.uploading", defaultMessage: "Đang tải tệp lên…", description: "Đang tải tệp lên" },
  uploaded: { id: "work.workflows.run.uploaded", defaultMessage: "Đã tải lên {n, plural, other {# tệp}}.", description: "Đã tải lên n tệp; {n} = số tệp (plural)" },
  usingStored: { id: "work.workflows.run.using-stored", defaultMessage: "Đang dùng mẫu đã lưu (phiên bản {version}, ngày {date}).", description: "Ô tệp có mẫu cố định: lượt chạy dùng mẫu đã lưu; {version} = số phiên bản, {date} = ngày lưu" },
  overrideHint: { id: "work.workflows.run.override-hint", defaultMessage: "Không cần chọn tệp. Chỉ chọn khi muốn dùng tệp khác cho riêng lượt chạy này; tiêu đề tệp phải giống mẫu đã lưu.", description: "Gợi ý dưới ô tệp có mẫu cố định" },
  overrideUsed: { id: "work.workflows.run.override-used", defaultMessage: "Lượt này dùng tệp vừa tải lên thay cho mẫu đã lưu.", description: "Đã chọn tệp khác cho riêng lượt chạy, thay cho mẫu đã lưu" },
});

export interface RunFileFieldProps {
  input: WorkflowInput;
  /** Mẫu đã lưu mới nhất của ô (chỉ ô `stored`); `null`/vắng ⇒ ô tệp như thường. */
  stored?: StoredTemplateVersion | null;
  uploaded?: string | string[];
  uploading: boolean;
  disabled: boolean;
  onFiles: (files: FileList | null) => void;
}

export function RunFileField({ input, stored, uploaded, uploading, disabled, onFiles }: RunFileFieldProps) {
  const id = `run-${input.name}`;
  const count = uploaded === undefined ? 0 : Array.isArray(uploaded) ? uploaded.length : 1;
  return (
    <Field id={id} label={input.label || input.name} hint={stored ? t(MSG.overrideHint) : inputTypeLabel(input.type)}>
      <div className="space-y-1">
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
          disabled={disabled}
          onChange={(event) => {
            onFiles(event.target.files);
            event.target.value = "";
          }}
          className="block w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
        />
        {uploading && <p className="text-xs text-muted">{t(MSG.uploading)}</p>}
        {count > 0 && <p className="text-xs text-status-ok">{t(MSG.uploaded, { n: count })}</p>}
      </div>
    </Field>
  );
}
