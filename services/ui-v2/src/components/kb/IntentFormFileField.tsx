/**
 * Ô tệp của thẻ form trong chat (access-request-chat-self-service R-1, kiểu `file`).
 * Tải qua `api.uploadRunFile` — cùng cửa với trang "Chạy quy trình" — và giữ KHOÁ KHO
 * làm giá trị của ô; trình duyệt không gửi đường dẫn tệp.
 */
import { useId, useState } from "react";
import { api } from "@/lib/api";
import { formatApiError } from "@/lib/teachErrors";
import type { KbFormField } from "@/lib/kbTypes";
import { Field } from "@/components/ui";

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
        setFailed("Tệp chưa được lưu vào kho dùng cho ca làm.");
        return;
      }
      setName(result.filename);
      onUploaded(result.key);
    } catch (err) {
      setFailed(formatApiError(err, "Không tải được tệp. Anh chị thử lại giúp em."));
    } finally {
      onUploading(false);
    }
  }

  const shown = error || failed;
  return (
    <Field id={id} label={field.label} required={field.required}>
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
        <p className="text-xs text-status-ok">{name ? `Đã tải lên: ${name}` : "Đã có tệp."}</p>
      )}
      {shown && <p id={`${id}-error`} className="text-xs text-status-err" role="alert">{shown}</p>}
    </Field>
  );
}
