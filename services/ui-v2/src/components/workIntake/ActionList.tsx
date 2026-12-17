/**
 * Thao tác của một bước (spec work-intake T-16; prototype `ol.acts`, P:409 + phím P:465). Enter (khi không
 * đang gõ IME) chèn thao tác trống NGAY SAU ô hiện tại rồi focus nó; nút × chỉ khi có ≥2 thao tác. Mọi thay đổi
 * qua reducer (`SET_ACTION` / `INSERT_ACTION` / `REMOVE_ACTION`).
 */
import { useEffect, useRef, type KeyboardEvent } from "react";
import { ReqMark } from "@/components/workIntake/FieldMarks";
import type { WorkIntakeAction } from "@/components/workIntake/workIntakeReducer";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  label: { id: "work.intake.step.actions.label", defaultMessage: "Làm gì ở bước này? Kể từng thao tác", description: "Nhãn danh sách thao tác của bước (P:409)" },
  coach: { id: "work.intake.step.actions.coach", defaultMessage: "Như đang chỉ cho người mới ngồi cạnh: mở trang nào, đăng nhập, bấm vào đâu, chọn gì, nhập gì, tải hay lưu file nào. Mỗi dòng một thao tác; bấm Enter để xuống thao tác tiếp theo.", description: "Gợi ý cách kể thao tác (P:409)" },
  example: { id: "work.intake.step.actions.example", defaultMessage: "Ví dụ: {text}", description: "Gợi ý trong ô thao tác; {text} = thao tác mẫu (P:401)" },
  next: { id: "work.intake.step.actions.next", defaultMessage: "Thao tác tiếp theo", description: "Gợi ý ô thao tác khi hết thao tác mẫu (P:401)" },
  aria: { id: "work.intake.step.actions.aria", defaultMessage: "Thao tác {n}", description: "Nhãn a11y của ô thao tác; {n} = số thứ tự kiểu 1.2" },
  remove: { id: "work.intake.step.actions.remove", defaultMessage: "Bỏ thao tác {n}", description: "Nhãn a11y nút bỏ thao tác; {n} = số thứ tự kiểu 1.2" },
  add: { id: "work.intake.step.actions.add", defaultMessage: "+ Thêm thao tác {n}", description: "Nút thêm thao tác; {n} = số thứ tự kiểu 1.3 (P:409)" },
});

export function ActionList({ stepKey, index, actions, examples, dispatch, required = false }: {
  stepKey: string;
  /** Số thứ tự bước (0-based). */
  index: number;
  actions: readonly string[];
  /** Gợi ý thao tác theo nơi làm (bảng WD `e`, mặc định ACT0). */
  examples: readonly string[];
  dispatch: (action: WorkIntakeAction) => void;
  /** Hiện dấu * (bước 1: phiếu cần ít nhất một bước có thao tác). */
  required?: boolean;
}) {
  const inputs = useRef<(HTMLInputElement | null)[]>([]);
  const focusNext = useRef<number | null>(null);
  useEffect(() => {
    if (focusNext.current === null) return;
    inputs.current[focusNext.current]?.focus();
    focusNext.current = null;
  });
  const n = (k: number) => `${index + 1}.${k + 1}`;
  const labelId = `wi-st-a-${index}`;
  const onKey = (k: number) => (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
    e.preventDefault();
    focusNext.current = k + 1;
    dispatch({ type: "INSERT_ACTION", key: stepKey, after: k });
  };
  return (
    <div className="wi-full">
      <span className="wi-wl" id={labelId}>{t(MSG.label)}{required ? <> <ReqMark /></> : null}</span>
      <p className="wi-coach" style={{ marginBottom: 8 }}>{t(MSG.coach)}</p>
      <ol className="wi-acts" aria-labelledby={labelId}>
        {actions.map((text, k) => (
          <li key={k}>
            <span className="wi-bn" aria-hidden="true">{n(k)}</span>
            <input
              ref={(el) => { inputs.current[k] = el; }} type="text" id={`wi-st-a-${index}-${k}`} value={text}
              placeholder={k < examples.length ? t(MSG.example, { text: examples[k]! }) : t(MSG.next)}
              aria-label={t(MSG.aria, { n: n(k) })}
              onChange={(e) => dispatch({ type: "SET_ACTION", key: stepKey, index: k, text: e.target.value })}
              onKeyDown={onKey(k)}
            />
            {actions.length > 1 ? (
              <button
                type="button" className="wi-x" aria-label={t(MSG.remove, { n: n(k) })}
                onClick={() => { focusNext.current = Math.max(0, k - 1); dispatch({ type: "REMOVE_ACTION", key: stepKey, index: k }); }}
              >×</button>
            ) : <span />}
          </li>
        ))}
      </ol>
      <button
        type="button" className="wi-btn wi-sm wi-addact"
        onClick={() => { focusNext.current = actions.length; dispatch({ type: "INSERT_ACTION", key: stepKey, after: actions.length - 1 }); }}
      >
        {t(MSG.add, { n: `${index + 1}.${actions.length + 1}` })}
      </button>
    </div>
  );
}
