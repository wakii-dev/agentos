/**
 * Một ô của form chạy, dựng từ KIỂU do schema tham số khai (R-5): ngày / ngày giờ
 * (picker), số, danh sách chọn, công tắc có/không, chữ. Lỗi (form hoặc server
 * `param_invalid`) hiện ngay dưới ô, gắn `aria-invalid` + `aria-describedby`.
 */
import { Field, TextInput } from "@/components/ui";
import type { WorkflowInput } from "@/lib/types";
import { fieldHint, fieldType, ruleOf, type RunFieldValue } from "@/components/runs/runFormModel";
import { htmlInputType } from "@/components/recording/paramRules";

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export interface TypedRunFieldProps {
  input: WorkflowInput;
  value: RunFieldValue | undefined;
  error: string | null;
  disabled?: boolean;
  onChange: (value: RunFieldValue) => void;
  onBlur?: () => void;
  /** Vẽ dấu bắt buộc (sao đỏ + chữ cho trình đọc màn hình) cạnh nhãn. */
  markRequired?: boolean;
}

export function TypedRunField({
  input, value, error, disabled, onChange, onBlur, markRequired,
}: TypedRunFieldProps) {
  const id = `run-${input.name}`;
  const type = fieldType(input);
  const rule = ruleOf(input);
  const errorId = `${id}-error`;
  const a11y = { "aria-invalid": error ? true : undefined, "aria-describedby": error ? errorId : undefined };
  const text = typeof value === "string" ? value : "";

  let control;
  if (type === "boolean") {
    const on = value === true;
    control = (
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={on}
        disabled={disabled}
        onClick={() => onChange(!on)}
        className={`relative h-6 w-11 rounded-full transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${on ? "bg-accent" : "bg-line"}`}
        {...a11y}
      >
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-card transition ${on ? "left-5" : "left-0.5"}`} aria-hidden="true" />
      </button>
    );
  } else if (type === "enum") {
    control = (
      <select id={id} className={SELECT_CLS} value={text} required={rule.required} disabled={disabled}
        onChange={(e) => onChange(e.target.value)} onBlur={onBlur} {...a11y}>
        <option value="">— Chọn —</option>
        {(rule.enum_values ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
      </select>
    );
  } else {
    const htmlType = htmlInputType(type);
    control = (
      <TextInput
        id={id}
        type={htmlType}
        step={type === "integer" ? 1 : type === "number" ? "any" : undefined}
        min={rule.min ?? undefined}
        max={rule.max ?? undefined}
        required={rule.required}
        disabled={disabled}
        value={text}
        onChange={(e) => onChange(e.target.value)}
        onBlur={onBlur}
        {...a11y}
      />
    );
  }

  return (
    <Field id={id} label={input.label || input.name} hint={fieldHint(input)} required={markRequired}>
      {control}
      {error && <p id={errorId} className="text-xs text-status-err" role="alert">{error}</p>}
    </Field>
  );
}
