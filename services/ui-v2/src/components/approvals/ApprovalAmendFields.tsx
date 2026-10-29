/**
 * Phần "Sửa trước khi duyệt" của hộp duyệt (spec access-request-chat-self-service R-10).
 *
 * Chỉ các ô bước duyệt khai `editable_inputs` (dữ liệu của quy trình — FE không biết tên ô
 * nào). Ô điền sẵn giá trị của lượt chạy; ô có lựa chọn từ server dùng ô chọn có tìm; giá
 * trị ngoài danh sách đề xuất được gắn cờ, KHÔNG chặn (R-11); ô chọn có tìm nhận cả chữ đã gõ
 * ("Dùng giá trị đã gõ", T-22). Server kiểm lại mọi giá trị
 * theo hợp đồng đầu vào và trả lỗi theo ô (`fieldErrors`).
 */
import { useId } from "react";
import { Badge, RequiredMark, TextInput } from "@/components/ui";
import { ApprovalOptionPicker } from "@/components/approvals/ApprovalOptionPicker";
import {
  OFF_SUGGESTED_LABEL, currentValue, isOffSuggested,
  type ApprovalAmendments, type ApprovalEditableField,
} from "@/lib/approvalAmendments";

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

function AmendField({ approvalId, field, value, error, disabled, onChange, onTermChange }: {
  approvalId: string;
  field: ApprovalEditableField;
  value: string;
  error?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
  onTermChange?: (term: string) => void;
}) {
  const id = `amend-${useId()}`;
  const before = currentValue(field);
  const changed = value.trim() !== before.trim();
  const off = isOffSuggested(field, value);
  const hintId = `${id}-hint`;

  let control;
  if (field.has_options) {
    control = (
      <ApprovalOptionPicker approvalId={approvalId} inputName={field.name} inputId={id} value={value}
        disabled={disabled} describedBy={hintId} invalid={Boolean(error)}
        onPick={(option) => onChange(option.value)} onTermChange={onTermChange} />
    );
  } else if (field.values?.length) {
    control = (
      <select id={id} className={SELECT_CLS} value={value} disabled={disabled} aria-describedby={hintId}
        onChange={(e) => onChange(e.target.value)}>
        {!field.required && <option value="">— Để trống —</option>}
        {field.values.map((v) => <option key={v} value={v}>{v}</option>)}
      </select>
    );
  } else {
    control = (
      <TextInput id={id} value={value} disabled={disabled} aria-describedby={hintId}
        maxLength={field.max_length ?? undefined} aria-invalid={error ? true : undefined}
        onChange={(e) => onChange(e.target.value)} />
    );
  }

  return (
    <div className="flex flex-col gap-1.5" data-amend-field={field.name}>
      <label htmlFor={id} className="text-sm font-medium text-ink">
        {field.label}
        {field.required && <RequiredMark />}
      </label>
      {control}
      <div id={hintId} className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>{value ? <>Giá trị: <strong className="font-medium text-ink">{value}</strong></> : "Chưa có giá trị"}</span>
        {changed && <span>· Đã sửa (trước: {before || "trống"})</span>}
        {off && <Badge className="bg-status-warn-bg text-status-warn">{OFF_SUGGESTED_LABEL}</Badge>}
      </div>
      {field.suggested && field.suggested.length > 0 && (
        <p className="text-xs text-muted">Đề xuất: {field.suggested.join(", ")}</p>
      )}
      {field.note && <p className="text-xs text-muted">{field.note}</p>}
      {error && <p className="text-xs text-status-err" role="alert">{error}</p>}
    </div>
  );
}

export function ApprovalAmendFields({
  approvalId, fields, edits, fieldErrors, disabled, onChange, onTermChange,
}: {
  approvalId: string;
  fields: ApprovalEditableField[];
  edits: ApprovalAmendments;
  fieldErrors?: Record<string, string>;
  disabled?: boolean;
  onChange: (name: string, value: string) => void;
  /** Chữ đang gõ (chưa chọn) trong ô chọn có tìm của từng ô (T-22). */
  onTermChange?: (name: string, term: string) => void;
}) {
  if (fields.length === 0) return null;
  return (
    <section className="flex flex-col gap-3 border-t border-line pt-4" aria-label="Sửa trước khi duyệt">
      <div>
        <h3 className="text-sm font-semibold text-ink">Sửa trước khi duyệt</h3>
        <p className="text-xs text-muted">
          Chỉ các ô quy trình cho phép sửa. Giá trị mới được kiểm lại trước khi chạy tiếp và ghi vết (ai, lúc nào, cũ → mới).
        </p>
      </div>
      {fields.map((field) => (
        <AmendField key={field.name} approvalId={approvalId} field={field}
          value={edits[field.name] ?? currentValue(field)} error={fieldErrors?.[field.name]}
          disabled={disabled} onChange={(v) => onChange(field.name, v)}
          onTermChange={(term) => onTermChange?.(field.name, term)} />
      ))}
    </section>
  );
}
