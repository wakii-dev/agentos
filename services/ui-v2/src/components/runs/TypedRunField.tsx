/**
 * Một ô của form chạy, dựng từ KIỂU do schema tham số khai (R-5): ngày (DatePicker design
 * system), ngày giờ (native), số, danh sách chọn, công tắc có/không, chữ. Lỗi (form hoặc
 * server `param_invalid`) hiện ngay dưới ô, gắn `aria-invalid` + `aria-describedby`.
 *
 * Danh sách chọn đi MỘT nhánh `<select>` cho cả ba nguồn (spec run-form-options-datepicker
 * R-1…R-3): `enum` tĩnh (`values`), lựa chọn đã nạp sẵn (`input.choices`, thẻ chat) và ô có
 * `x-agentos-options-from` (prop `options` do trang chạy nạp). Nạp dở ⇒ select khoá "Đang lấy
 * danh sách…"; lỗi ⇒ câu lỗi + nút Thử lại, select khoá — KHÔNG rơi về ô chữ tự do.
 */
import { Button, DatePicker, Field, TextInput } from "@/components/ui";
import type { InputChoice, WorkflowInput } from "@/lib/types";
import {
  fieldHint, fieldType, hasOptionsSource, ruleOf, staticChoices, type FieldChoices, type RunFieldValue,
} from "@/components/runs/runFormModel";
import { htmlInputType } from "@/components/recording/paramRules";
import { useTouchSurface } from "@/components/kb/touchSurface";
import { defineMessages, t } from "@/lib/i18n";

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60";

export const RUN_FIELD = defineMessages({
  pickOne: { id: "work.runs.field.pick-one", defaultMessage: "— Chọn —", description: "Lựa chọn trống đầu danh sách của ô chọn" },
  unavailable: { id: "work.runs.field.unavailable", defaultMessage: "— Chưa có danh sách để chọn —", description: "Lựa chọn trống của ô chọn khi không lấy được danh sách (lý do ở ngay dưới ô)" },
  loading: { id: "work.runs.field.loading", defaultMessage: "Đang lấy danh sách…", description: "Ô chọn đang nạp danh sách lựa chọn" },
  retry: { id: "work.runs.field.retry", defaultMessage: "Thử lại", description: "Nút nạp lại danh sách lựa chọn" },
  retryLabel: { id: "work.runs.field.retry-label", defaultMessage: "Thử lại lấy danh sách {label}", description: "aria-label nút nạp lại danh sách; {label} = nhãn ô" },
});

/** Chữ của một lựa chọn trong dropdown: nhãn, kèm gợi ý nếu có (R-2 — chỉ hiển thị). */
export function choiceText(choice: InputChoice): string {
  return choice.hint ? `${choice.label} · ${choice.hint}` : choice.label;
}

export interface TypedRunFieldProps {
  input: WorkflowInput;
  value: RunFieldValue | undefined;
  error: string | null;
  disabled?: boolean;
  onChange: (value: RunFieldValue) => void;
  onBlur?: () => void;
  /** Vẽ dấu bắt buộc (sao đỏ + chữ cho trình đọc màn hình) cạnh nhãn. */
  markRequired?: boolean;
  /** Gợi ý thêm do trang chạy dựng (vd "để trống để tự lấy từ …", R-3); nối sau gợi ý định dạng. */
  extraHint?: string;
  /** Danh sách đã nạp của ô có nguồn (trang chạy truyền vào); `onRetry` nạp lại khi lỗi. */
  options?: FieldChoices & { onRetry?: () => void };
}

type A11y = { "aria-invalid": true | undefined; "aria-describedby": string | undefined };

/** Danh sách của ô theo thứ tự ưu tiên: nạp từ server → tĩnh → `enum_values` → không có. */
function choicesOf(input: WorkflowInput, options?: TypedRunFieldProps["options"]): FieldChoices | null {
  if (options) return options;
  const fixed = staticChoices(input);
  if (fixed) return fixed;
  if (hasOptionsSource(input)) return { choices: [], error: null, loading: false };
  if (fieldType(input) === "enum") {
    return { choices: (ruleOf(input).enum_values ?? []).map((v) => ({ value: v, label: v, hint: null })), error: null, loading: false };
  }
  return null;
}

function SelectControl({ id, label, state, text, required, disabled, a11y, onChange, onBlur, onRetry }: {
  id: string; label: string; state: FieldChoices; text: string; required: boolean; disabled?: boolean; a11y: A11y;
  onChange: (value: string) => void; onBlur?: () => void; onRetry?: () => void;
}) {
  const loadErrorId = `${id}-options-error`;
  const describedBy = [a11y["aria-describedby"], state.error ? loadErrorId : undefined].filter(Boolean).join(" ") || undefined;
  return (
    <>
      <select
        id={id}
        className={SELECT_CLS}
        value={text}
        required={required}
        disabled={disabled || state.loading || state.error !== null}
        aria-busy={state.loading || undefined}
        aria-invalid={a11y["aria-invalid"]}
        aria-describedby={describedBy}
        onChange={(e) => onChange(e.target.value)}
        onBlur={onBlur}
      >
        <option value="">{t(state.loading ? RUN_FIELD.loading : state.error ? RUN_FIELD.unavailable : RUN_FIELD.pickOne)}</option>
        {state.choices.map((c) => <option key={c.value} value={c.value}>{choiceText(c)}</option>)}
      </select>
      {state.error && (
        <div className="flex flex-wrap items-center gap-2">
          <p id={loadErrorId} className="text-sm leading-5 text-status-err" role="alert">{state.error}</p>
          {onRetry && (
            <Button type="button" variant="ghost" className="px-3 py-1 text-xs" aria-label={t(RUN_FIELD.retryLabel, { label })} onClick={onRetry}>
              {t(RUN_FIELD.retry)}
            </Button>
          )}
        </div>
      )}
    </>
  );
}

export function TypedRunField({
  input, value, error, disabled, onChange, onBlur, markRequired, options, extraHint,
}: TypedRunFieldProps) {
  const touch = useTouchSurface();
  const id = `run-${input.name}`;
  const type = fieldType(input);
  const rule = ruleOf(input);
  const label = input.label || input.name;
  const errorId = `${id}-error`;
  const a11y: A11y = { "aria-invalid": error ? true : undefined, "aria-describedby": error ? errorId : undefined };
  const text = typeof value === "string" ? value : "";
  const choices = choicesOf(input, options);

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
  } else if (choices) {
    control = (
      <SelectControl id={id} label={label} state={choices} text={text} required={!!rule.required}
        disabled={disabled} a11y={a11y} onChange={onChange} onBlur={onBlur} onRetry={options?.onRetry} />
    );
  } else if (type === "date" && touch) {
    // Bề mặt cảm ứng: ô ngày gốc (bánh xe/lịch của hệ điều hành); giá trị vẫn là ISO `yyyy-MM-dd`.
    control = (
      <TextInput id={id} type="date" required={rule.required} disabled={disabled} value={text}
        onChange={(e) => onChange(e.target.value)} onBlur={onBlur} {...a11y} />
    );
  } else if (type === "date") {
    control = (
      <DatePicker id={id} value={text} required={rule.required} disabled={disabled}
        onChange={onChange} onBlur={onBlur} {...a11y} />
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
    <Field id={id} label={label} hint={[fieldHint(input), extraHint].filter(Boolean).join(" · ") || undefined} required={markRequired}>
      {control}
      {error && <p id={errorId} className="text-xs text-status-err" role="alert">{error}</p>}
    </Field>
  );
}
