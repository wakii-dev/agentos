/**
 * Ô tệp của thẻ form trong chat (access-request-chat-self-service R-1, kiểu `file`).
 * Tải qua `api.uploadRunFile` — cùng cửa với trang "Chạy quy trình" — và giữ KHOÁ KHO
 * làm giá trị của ô; trình duyệt không gửi đường dẫn tệp.
 *
 * Ô có `sample` (spec run-input-sample-file R-5) ⇒ nút "Tải file mẫu" kèm tên tệp, tải qua CÙNG
 * đường với form chạy (`SampleDownloadButton`, route `?role=sample`).
 * File mẫu chỉ để tham khảo: KHÔNG điền vào giá trị của ô — ô vẫn đòi người dùng tải tệp lên.
 */
import { useId, useState } from "react";
import { api } from "@/lib/api";
import { formatApiError } from "@/lib/teachErrors";
import type { KbFormField } from "@/lib/kbTypes";
import { Field } from "@/components/ui";
import { SampleDownloadButton } from "@/components/runs/SampleDownloadButton";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  notStored: { id: "kb.intent-form-file-field.not-stored", defaultMessage: "Tệp chưa được lưu vào kho dùng cho ca làm.", description: "Lỗi tệp chưa lưu" },
  uploadError: { id: "kb.intent-form-file-field.upload-error", defaultMessage: "Không tải được tệp. Anh chị thử lại giúp em.", description: "Lỗi tải tệp" },
  uploaded: { id: "kb.intent-form-file-field.uploaded", defaultMessage: "Đã tải lên: {name}", description: "Tệp đã tải" },
  hasFile: { id: "kb.intent-form-file-field.has-file", defaultMessage: "Đã có tệp.", description: "Đã có tệp" },
  sampleDownload: { id: "kb.intent-form-file-field.sample-download", defaultMessage: "Tải file mẫu", description: "Nút tải file mẫu của ô tệp trong thẻ form chat (chỉ để tham khảo, không phải dữ liệu lượt chạy)" },
  sampleDownloadLabel: { id: "kb.intent-form-file-field.sample-download-label", defaultMessage: "Tải file mẫu {name}", description: "Nhãn a11y nút tải file mẫu; {name} = tên tệp mẫu" },
});

export function IntentFormFileField({ field, uploaded, disabled, error, onUploading, onUploaded }: {
  field: KbFormField;
  /** Khoá kho đã có ("" = chưa có tệp). */
  uploaded: string;
  disabled?: boolean;
  error: string | null;
  onUploading: (busy: boolean) => void;
  onUploaded: (key: string) => void;
}) {
  const id = `form-file-${useId()}`;
  const [name, setName] = useState("");
  const [failed, setFailed] = useState("");

  async function upload(file: File | undefined) {
    if (!file) return;
    setFailed("");
    onUploading(true);
    onUploaded("");
    try {
      const result = await api.uploadRunFile(file);
      if (!result.key) {
        setFailed(t(MSG.notStored));
        return;
      }
      setName(result.filename);
      onUploaded(result.key);
    } catch (err) {
      setFailed(formatApiError(err, t(MSG.uploadError)));
    } finally {
      onUploading(false);
    }
  }

  const shown = error || failed;
  return (
    <Field id={id} label={field.label} required={field.required}>
      {field.sample && (
        <SampleDownloadButton workflowId={field.sample.workflow_id} version={field.sample} label={t(MSG.sampleDownload)}
          ariaLabel={t(MSG.sampleDownloadLabel, { name: field.sample.filename })} testId={`form-sample-${field.sample.input_name}`} />
      )}
      <input
        id={id}
        type="file"
        disabled={disabled}
        aria-invalid={shown ? true : undefined}
        aria-describedby={shown ? `${id}-error` : undefined}
        onChange={(event) => {
          void upload(event.target.files?.[0]);
          event.target.value = "";
        }}
        className="block w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
      />
      {uploaded && (
        <p className="text-xs text-status-ok">{name ? t(MSG.uploaded, { name }) : t(MSG.hasFile)}</p>
      )}
      {shown && <p id={`${id}-error`} className="text-xs text-status-err" role="alert">{shown}</p>}
    </Field>
  );
}
