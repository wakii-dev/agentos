/**
 * Thẻ `form` của Cổng ý định NGAY TRONG chat Portal (spec access-request-chat-self-service
 * R-1/R-2). Cùng hợp đồng thẻ với Cowork (`apps/cowork/src/ui/FormCardView.tsx`) — hai cây
 * build riêng nên dùng lại HỢP ĐỒNG, không dùng lại component.
 *
 * - Chỉ vẽ ô server gửi (đã là các ô còn thiếu); `note` hiện dưới ô, ô `derived` có câu
 *   "em suy ra từ link".
 * - Ô dùng lại `TypedRunField` của form chạy (ngày/số/lựa chọn/công tắc); ô tệp tải qua
 *   `api.uploadRunFile` như trang "Chạy quy trình".
 * - Gửi ⇒ `onSubmit(title, form)`; nơi gọi đưa nó vào lượt chat kế (`POST /kb/chat` với
 *   `form`). Câu trả lời (thẻ xác nhận, form hỏi lại kèm lý do, hay câu giữ lại) là lượt kế
 *   — thẻ này chỉ khoá lại sau khi gửi để không gửi hai lần.
 */
import { useState, type FormEvent } from "react";
import { Send } from "lucide-react";
import type { KbChatForm, KbFormCard, KbFormField } from "@/lib/kbTypes";
import { Button, ErrorNote } from "@/components/ui";
import { TypedRunField } from "@/components/runs/TypedRunField";
import { fieldError, type RunFieldValue } from "@/components/runs/runFormModel";
import { IntentFormFileField } from "@/components/kb/IntentFormFileField";
import {
  fieldInput, fieldNote, formSubmission, initialFormValues, initialUploads, isFileField,
} from "@/components/kb/intentFormModel";
import { useTouchSurface } from "@/components/kb/touchSurface";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  sending: { id: "kb.intent-form-card.sending", defaultMessage: "Đang gửi…", description: "Chữ thẻ biểu mẫu ý định" },
  sent: { id: "kb.intent-form-card.sent", defaultMessage: "Đã gửi — em đang kiểm thông tin.", description: "Chữ thẻ biểu mẫu ý định" },
  fixErrors: { id: "kb.intent-form-card.fix-errors", defaultMessage: "Anh chị kiểm lại các ô đánh dấu giúp em.", description: "Chữ thẻ biểu mẫu ý định" },
  uploading: { id: "kb.intent-form-card.uploading", defaultMessage: "Đang tải tệp lên…", description: "Chữ thẻ biểu mẫu ý định" },
  requiredLegend: { id: "kb.intent-form-card.required-legend", defaultMessage: "là ô bắt buộc", description: "Chữ thẻ biểu mẫu ý định" },
  star: { id: "kb.intent-form-card.star", defaultMessage: "Dấu sao", description: "Chữ ẩn cho dấu * bắt buộc" },
  more: { id: "kb.intent-form-card.more", defaultMessage: "Tuỳ chọn thêm", description: "Tiêu đề mục tuỳ chọn thêm" },
});

export interface IntentFormCardProps {
  card: KbFormCard;
  disabled?: boolean;
  /** Gửi giá trị của thẻ vào lượt chat kế; vắng ⇒ thẻ không vẽ (bề mặt không gửi được). */
  onSubmit?: (title: string, form: KbChatForm) => void;
}

export const FORM_CARD = translatedTable({
  sending: MSG.sending, sent: MSG.sent, fixErrors: MSG.fixErrors, uploading: MSG.uploading,
  requiredLegend: MSG.requiredLegend,
});

export function IntentFormCard({ card, disabled, onSubmit }: IntentFormCardProps) {
  const [values, setValues] = useState<Record<string, RunFieldValue>>(() => initialFormValues(card));
  const [uploads, setUploads] = useState<Record<string, string>>(() => initialUploads(card));
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [uploading, setUploading] = useState(false);
  const [sent, setSent] = useState(false);
  const touch = useTouchSurface();
  if (!onSubmit) return null;

  const busy = !!disabled || sent || uploading;
  const titleId = `form-${card.turn_id}-title`;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !onSubmit) return;
    const result = formSubmission(card, values, uploads);
    setErrors(result.errors);
    if (!result.form) return;
    setSent(true);
    onSubmit(card.title, result.form);
  }

  function errorOf(field: KbFormField): string | null {
    if (errors[field.name]) return errors[field.name];
    if (isFileField(field) || !touched[field.name]) return null;
    return fieldError(fieldInput(field), values[field.name]);
  }

  function row(field: KbFormField) {
    const note = fieldNote(field);
    return (
      <div key={field.name} className="flex flex-col gap-1" data-field={field.name}>
        {isFileField(field) ? (
          <IntentFormFileField
            field={field}
            uploaded={uploads[field.name] ?? ""}
            disabled={busy}
            error={errors[field.name] ?? null}
            onUploading={setUploading}
            onUploaded={(key) => {
              setUploads((all) => {
                const next = { ...all };
                if (key) next[field.name] = key;
                else delete next[field.name];
                return next;
              });
              setErrors(({ [field.name]: _drop, ...rest }) => { void _drop; return rest; });
            }}
          />
        ) : (
          <TypedRunField
            input={fieldInput(field)}
            markRequired={!!field.required}
            value={values[field.name]}
            disabled={busy}
            error={errorOf(field)}
            onChange={(next) => {
              setValues((all) => ({ ...all, [field.name]: next }));
              setErrors(({ [field.name]: _drop, ...rest }) => { void _drop; return rest; });
            }}
            onBlur={() => setTouched((all) => ({ ...all, [field.name]: true }))}
          />
        )}
        {note && <p className="text-xs text-muted" data-field-note={field.name}>{note}</p>}
      </div>
    );
  }

  const hasErrors = Object.keys(errors).length > 0;
  return (
    <form
      noValidate
      aria-labelledby={titleId}
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-xl border border-line bg-card-2 p-3"
      data-card="form"
      data-form-id={card.form_id}
    >
      <p id={titleId} className="text-sm font-semibold text-ink">{card.title}</p>
      {[...card.fields, ...card.advanced].some((f) => f.required) && (
        <p className="text-xs text-muted" data-required-legend>
          <span aria-hidden="true" className="text-status-err">*</span>
          <span className="sr-only">{t(MSG.star)}</span> {FORM_CARD.requiredLegend}
        </p>
      )}
      <div className="grid gap-3">{card.fields.map(row)}</div>
      {card.advanced.length > 0 && (
        <details className="rounded-xl border border-line-soft bg-card px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium text-muted">{t(MSG.more)}</summary>
          <div className="mt-3 grid gap-3">{card.advanced.map(row)}</div>
        </details>
      )}
      {hasErrors && <ErrorNote message={FORM_CARD.fixErrors} />}
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          disabled={busy}
          aria-label={`${card.submit_label}: ${card.title}`}
          className={touch ? "min-h-12 w-full justify-center" : undefined}
        >
          <Send className="h-4 w-4" aria-hidden="true" />
          {sent ? FORM_CARD.sending : card.submit_label}
        </Button>
        {uploading && <span className="text-xs text-muted">{FORM_CARD.uploading}</span>}
        {sent && <span className="text-xs text-muted" role="status">{FORM_CARD.sent}</span>}
      </div>
    </form>
  );
}
