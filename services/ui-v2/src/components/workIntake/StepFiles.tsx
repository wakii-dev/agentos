/**
 * Ô tệp của một bước (spec work-intake T-16; prototype `label.file`, P:410). Chọn tệp ⇒ tải NGAY và THAY tệp
 * cũ của bước + vai trò (hook `uploadFiles(…, replace)`, prototype P:460; kiểm trước bằng trần của server) — chọn
 * lại là cách sửa tệp gửi nhầm; gỡ từng tệp ở bộ chọn bước thiếu file. Hiện tên các tệp đã lưu, class `has`
 * khi đã có. `accept` = `settings.allowed_types` nguyên chuỗi.
 */
import type { ReactNode } from "react";
import type { WorkIntakeAttachment, WorkIntakeAttachmentRole } from "@/lib/workIntakeTypes";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  choose: { id: "work.intake.step.file.choose", defaultMessage: "Bấm để chọn file", description: "Chữ trong ô chọn tệp khi chưa có tệp (P:410)" },
});

export function StepFiles({ stepKey, role, label, ariaLabel, attachments, accept, onFiles }: {
  stepKey: string;
  role: WorkIntakeAttachmentRole;
  label: ReactNode;
  ariaLabel: string;
  attachments: readonly WorkIntakeAttachment[];
  accept: string;
  onFiles: (stepKey: string, role: WorkIntakeAttachmentRole, files: File[]) => void;
}) {
  const names = [...new Set(attachments.filter((a) => a.step_key === stepKey && a.role === role).map((a) => a.file_name))];
  return (
    <div>
      <span className="wi-wl">{label}</span>
      <label className={`wi-file${names.length ? " wi-has" : ""}`}>
        <input
          type="file" multiple accept={accept} aria-label={ariaLabel}
          onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ""; onFiles(stepKey, role, files); }}
        />
        <span>{names.join(", ") || t(MSG.choose)}</span>
      </label>
    </div>
  );
}
