/**
 * Các ô chữ / ngày của hộp thoại "Thêm văn bản" + khung nhóm của hộp thoại (#3126). Tách khỏi
 * `DocumentUploadForm` vì ngân sách 300 dòng của `.tsx`; presentational — biểu mẫu sở hữu dữ
 * liệu, kiểm lỗi và gọi API. Ô bắt buộc dùng `Field required` (dấu sao chung của Portal).
 */
import type { ReactNode } from "react";
import type { UploadField, UploadFieldErrors } from "@/lib/kbDocLabels";
import { Field, TextInput, fieldErrorProps } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  docTitle: { id: "kb.document-upload-form.doc-title", defaultMessage: "Tiêu đề", description: "Nhãn" },
  docTitleHint: { id: "kb.document-upload-form.doc-title-hint", defaultMessage: "Để trống sẽ dùng tên tệp hoặc tên suy từ liên kết.", description: "Gợi ý" },
  code: { id: "kb.document-upload-form.code", defaultMessage: "Mã văn bản", description: "Nhãn" },
  codeHint: { id: "kb.document-upload-form.code-hint", defaultMessage: "Bắt buộc. Ví dụ: QĐ-2026-015. Trùng mã với văn bản đang mở thì hệ thống gợi ý dùng văn bản mới này để thay văn bản cũ.", description: "Gợi ý" },
  from: { id: "kb.document-upload-form.from", defaultMessage: "Hiệu lực từ", description: "Nhãn" },
  fromHint: { id: "kb.document-upload-form.from-hint", defaultMessage: "Bắt buộc. Được chọn ngày quá khứ, hôm nay hoặc tương lai.", description: "Gợi ý" },
  to: { id: "kb.document-upload-form.to", defaultMessage: "Hết hiệu lực", description: "Nhãn" },
  toHint: { id: "kb.document-upload-form.to-hint", defaultMessage: "Để trống nếu còn hiệu lực vô hạn. Nếu có: phải sau hôm nay và sau ngày hiệu lực.", description: "Gợi ý" },
  owner: { id: "kb.document-upload-form.owner", defaultMessage: "Đầu mối liên hệ", description: "Nhãn" },
  ownerHint: { id: "kb.document-upload-form.owner-hint", defaultMessage: "Hiện trong lời từ chối khi thiếu căn cứ.", description: "Gợi ý" },
});

export interface UploadMeta {
  title: string; docCode: string; effectiveFrom: string; effectiveTo: string; ownerContact: string;
}

/** Một nhóm ô của hộp thoại: tiêu đề nhỏ + đường kẻ ngăn với nhóm trên. */
export function UploadSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4 border-t border-line pt-4">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h3>
      {children}
    </section>
  );
}

export function DocUploadMetaFields({ value, onChange, errors, focusId, children }: {
  value: UploadMeta;
  onChange: (key: keyof UploadMeta, next: string) => void;
  errors: UploadFieldErrors;
  /** `id` của ô theo tên lỗi — biểu mẫu focus ô lỗi đầu tiên qua các id này. */
  focusId: Record<UploadField, string>;
  /** Ô danh mục — nằm sau các ô ngày, trước đầu mối liên hệ. */
  children: ReactNode;
}) {
  const err = (k: UploadField) => fieldErrorProps(focusId[k], errors[k]);
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t(MSG.docTitle)} id="kb-title" hint={t(MSG.docTitleHint)}>
        <TextInput id="kb-title" value={value.title} onChange={(e) => onChange("title", e.target.value)} />
      </Field>
      <Field label={t(MSG.code)} id={focusId.docCode} required hint={t(MSG.codeHint)} error={errors.docCode}>
        <TextInput id={focusId.docCode} value={value.docCode} aria-required="true" {...err("docCode")}
          onChange={(e) => onChange("docCode", e.target.value)} />
      </Field>
      <Field label={t(MSG.from)} id={focusId.effectiveFrom} required hint={t(MSG.fromHint)} error={errors.effectiveFrom}>
        <TextInput id={focusId.effectiveFrom} type="date" value={value.effectiveFrom} aria-required="true"
          {...err("effectiveFrom")} onChange={(e) => onChange("effectiveFrom", e.target.value)} />
      </Field>
      <Field label={t(MSG.to)} id={focusId.effectiveTo} hint={t(MSG.toHint)} error={errors.effectiveTo}>
        <TextInput id={focusId.effectiveTo} type="date" value={value.effectiveTo} {...err("effectiveTo")}
          onChange={(e) => onChange("effectiveTo", e.target.value)} />
      </Field>
      <div className="sm:col-span-2">{children}</div>
      <Field label={t(MSG.owner)} id="kb-owner" hint={t(MSG.ownerHint)}>
        <TextInput id="kb-owner" value={value.ownerContact} onChange={(e) => onChange("ownerContact", e.target.value)} />
      </Field>
    </div>
  );
}
